// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { fetchProjects } from "@/api/ProjectsApi";
import { withStore } from "@/testing/withStore";
import { useProjects } from "./useProjects";

vi.mock("@/api/ProjectsApi", () => ({ fetchProjects: vi.fn() }));
vi.mock("@/api/HealthApi", () => ({ authReady: () => Promise.resolve() }));
vi.mock("@/services/LiveFeedService", () => ({
  liveState: vi.fn(),
  subscribeLive: () => () => undefined,
}));

beforeEach(() => {
  vi.mocked(fetchProjects).mockReset().mockResolvedValue([]);
});

it("fetches the projects once for any number of components reading them", async () => {
  const first = renderHook(() => useProjects(), { wrapper: withStore });
  const second = renderHook(() => useProjects(), { wrapper: withStore });
  expect(first.result.current.loading).toBe(true);
  await vi.waitFor(() => expect(first.result.current.loading).toBe(false));
  expect(fetchProjects).toHaveBeenCalledTimes(1);
  expect(second.result.current.loading).toBe(false);
});
