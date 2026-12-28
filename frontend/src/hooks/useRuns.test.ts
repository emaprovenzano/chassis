// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { listRuns } from "@/api/RunsApi";
import { liveState } from "@/services/LiveFeedService";
import { RUNS_FALLBACK_MS } from "@/services/RunsService";
import { withStore } from "@/testing/withStore";
import { useRuns } from "./useRuns";

vi.mock("@/api/RunsApi", () => ({ listRuns: vi.fn() }));
vi.mock("@/services/LiveFeedService", () => ({
  liveState: vi.fn(),
  subscribeLive: () => () => undefined,
}));

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(listRuns).mockReset().mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
});

it("does not poll the runs while the event stream is open", async () => {
  vi.mocked(liveState).mockReturnValue("open");
  renderHook(() => useRuns(), { wrapper: withStore });
  await vi.advanceTimersByTimeAsync(0);
  expect(listRuns).toHaveBeenCalledTimes(1); // the first load

  await vi.advanceTimersByTimeAsync(RUNS_FALLBACK_MS * 3);
  expect(listRuns).toHaveBeenCalledTimes(1);
});

it("polls every minute as a fallback while the stream is down", async () => {
  vi.mocked(liveState).mockReturnValue("error");
  renderHook(() => useRuns(), { wrapper: withStore });
  await vi.advanceTimersByTimeAsync(0);
  expect(listRuns).toHaveBeenCalledTimes(1);

  await vi.advanceTimersByTimeAsync(RUNS_FALLBACK_MS);
  expect(listRuns).toHaveBeenCalledTimes(2);
});

it("fetches the runs once for any number of components reading them", async () => {
  vi.mocked(liveState).mockReturnValue("open");
  const first = renderHook(() => useRuns(), { wrapper: withStore });
  const second = renderHook(() => useRuns(), { wrapper: withStore });
  await vi.advanceTimersByTimeAsync(0);
  expect(listRuns).toHaveBeenCalledTimes(1);
  expect(first.result.current.loading).toBe(false);
  expect(second.result.current.runs).toBe(first.result.current.runs);
});

it("says loading until the first answer, then empty is a loaded list", async () => {
  vi.mocked(liveState).mockReturnValue("open");
  const { result } = renderHook(() => useRuns(), { wrapper: withStore });
  expect(result.current.loading).toBe(true);
  await vi.advanceTimersByTimeAsync(0);
  expect(result.current.loading).toBe(false);
  expect(result.current.runs).toEqual([]);
});
