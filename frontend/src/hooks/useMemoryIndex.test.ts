// @vitest-environment jsdom
import { renderHook, waitFor, act } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  fetchMemory,
  fetchStagingNotes,
  fetchUserMemory,
} from "@/services/MemoryService";
import { useMemoryIndex } from "./useMemoryIndex";

vi.mock("@/services/MemoryService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/MemoryService")>()),
  fetchMemory: vi.fn(),
  fetchUserMemory: vi.fn(),
  fetchStagingNotes: vi.fn(),
}));

const notes = (n: number) =>
  Array.from({ length: n }, (_, id) => ({ id })) as never;

beforeEach(() => {
  vi.mocked(fetchMemory).mockResolvedValue({ files: [] } as never);
  vi.mocked(fetchUserMemory).mockResolvedValue({
    files: [],
    pending: 2,
  } as never);
});

describe("useMemoryIndex queue count", () => {
  it("counts the notes pending in the project's queue, apart from the user proposals", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue(notes(23));

    const { result } = renderHook(() => useMemoryIndex());

    await waitFor(() => expect(result.current.queuePending).toBe(23));
    expect(result.current.userPending).toBe(2);
    expect(fetchStagingNotes).toHaveBeenCalledWith({
      status: "pending",
      limit: 100,
    });
  });

  it("counts again after a refresh (a note applied or rejected)", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue(notes(3));
    const { result } = renderHook(() => useMemoryIndex());
    await waitFor(() => expect(result.current.queuePending).toBe(3));

    vi.mocked(fetchStagingNotes).mockResolvedValue(notes(2));
    act(() => result.current.refresh());

    await waitFor(() => expect(result.current.queuePending).toBe(2));
  });

  it("shows zero when the queue cannot be read", async () => {
    vi.mocked(fetchStagingNotes).mockRejectedValue(new Error("down"));

    const { result } = renderHook(() => useMemoryIndex());

    await waitFor(() => expect(fetchStagingNotes).toHaveBeenCalled());
    expect(result.current.queuePending).toBe(0);
  });
});
