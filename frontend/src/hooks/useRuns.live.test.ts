// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { listRuns } from "@/api/RunsApi";
import type { LivePayload } from "@/services/LiveFeedService";
import { resetProjectId } from "@/services/RouteService";
import { withStore } from "@/testing/withStore";
import { useRuns } from "./useRuns";

let push: (payload: LivePayload) => void = () => undefined;

vi.mock("@/api/RunsApi", () => ({ listRuns: vi.fn() }));
vi.mock("@/services/LiveFeedService", () => ({
  liveState: () => "open",
  subscribeLive: (listener: (payload: LivePayload) => void) => {
    push = listener;
    return () => undefined;
  },
}));

const payload = (runs: string): LivePayload => ({
  projects: { "alpha-111111": { running: 0, needs_you: 0, runs } },
});

beforeEach(() => {
  vi.useFakeTimers();
  window.history.replaceState(null, "", "/p/alpha-111111/");
  resetProjectId();
  vi.mocked(listRuns).mockReset().mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
});

it("asks for the runs once on load even when the stream's first digest arrives", async () => {
  renderHook(() => useRuns(), { wrapper: withStore });
  await act(() => vi.advanceTimersByTimeAsync(0));
  push(payload("d1")); // the stream connects and says its digest
  await act(() => vi.advanceTimersByTimeAsync(200));
  expect(listRuns).toHaveBeenCalledTimes(1);

  push(payload("d2")); // a real change still refetches
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(listRuns).toHaveBeenCalledTimes(2);
});
