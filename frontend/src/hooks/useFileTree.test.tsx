// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { fetchRepos, fetchTree } from "@/api/FilesApi";
import { useFileTree } from "./useFileTree";

vi.mock("@/api/FilesApi", () => ({
  fetchTree: vi.fn(),
  fetchRepos: vi.fn(),
}));

afterEach(() => {
  vi.clearAllMocks();
});

const tree = (
  entries: Array<{ name: string; path: string; type: "dir" | "file" }>
) => ({
  path: "",
  entries: entries.map((entry) => ({ ...entry, size: 0, mtime: 0 })),
});

it("loads a folder once, and reload() fetches the root and the expanded folders again", async () => {
  vi.mocked(fetchRepos).mockResolvedValue([]);
  vi.mocked(fetchTree).mockResolvedValue(
    tree([{ name: "src", path: "src", type: "dir" }])
  );

  const { result } = renderHook(() => useFileTree());
  await waitFor(() => expect(fetchTree).toHaveBeenCalledWith(""));
  const initialCalls = vi.mocked(fetchTree).mock.calls.length;

  act(() => result.current.toggle("src"));
  await waitFor(() => expect(fetchTree).toHaveBeenCalledWith("src"));
  const afterToggle = vi.mocked(fetchTree).mock.calls.length;

  await act(() => result.current.reload());
  const paths = vi
    .mocked(fetchTree)
    .mock.calls.slice(afterToggle)
    .map((call) => call[0]);
  expect(paths).toContain("");
  expect(paths).toContain("src");
  expect(initialCalls).toBeGreaterThan(0);
});

it("reports a failing folder and clears the error when the reload works", async () => {
  vi.mocked(fetchRepos).mockResolvedValue([]);
  vi.mocked(fetchTree)
    .mockResolvedValueOnce(tree([]))
    .mockRejectedValueOnce(new Error("nope"))
    .mockResolvedValueOnce(tree([{ name: "a", path: "a", type: "file" }]));

  const { result } = renderHook(() => useFileTree());
  await waitFor(() => expect(fetchTree).toHaveBeenCalled());
  await act(() => result.current.reload());
  expect(result.current.error).toBe("nope");
  await act(() => result.current.reload());
  expect(result.current.error).toBeNull();
});
