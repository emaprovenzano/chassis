// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LivePayload } from "@/services/LiveFeedService";
import { listConnections } from "@/services/SessionsService";
import { useConnections } from "./useConnections";

let emit: (payload: LivePayload) => void = () => undefined;

vi.mock("@/services/LiveFeedService", () => ({
  subscribeLive: (listener: (payload: LivePayload) => void) => {
    emit = listener;
    return () => undefined;
  },
}));

vi.mock("@/services/SessionsService", () => ({
  listConnections: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(listConnections).mockResolvedValue([]);
});

describe("useConnections", () => {
  it("reads the catalog again when the server announces a new model list", async () => {
    const { result } = renderHook(() => useConnections());
    await act(async () => undefined);
    expect(listConnections).toHaveBeenCalledTimes(1);

    await act(async () => emit({ projects: {}, models: 0 })); // nothing refreshed yet
    expect(listConnections).toHaveBeenCalledTimes(1);

    await act(async () => emit({ projects: {}, models: 1 }));
    expect(listConnections).toHaveBeenCalledTimes(2);

    await act(async () => emit({ projects: {}, models: 1 })); // same list: no new read
    expect(listConnections).toHaveBeenCalledTimes(2);

    await act(async () => emit({ projects: {}, models: 2 }));
    expect(listConnections).toHaveBeenCalledTimes(3);
    expect(result.current.error).toBeNull();
  });
});
