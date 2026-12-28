// @vitest-environment jsdom
import { act, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectCard, RunSummary } from "@/globals/ts/types/ResInterfaces";
import { currentProjectId, resetProjectId } from "@/services/RouteService";
import { renderApp, renderShell } from "@/testing/renderRoute";
import { makeRun } from "@/testing/runs";
import { EMPTY_CONTEXT_SCAN } from "@/testing/context";

/**
 * Idle cost of one window, counted instead of guessed.
 *
 * A window is the shell plus its project frames: the shell and one frame are rendered here, and
 * the hidden frames are covered by the `tabs` message the shell sends (their timers return early).
 * The first five seconds are the mount burst (health, project, runs, usage…): only what happens
 * after that is "idle". The event stream is faked, as a browser has one.
 */

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const RUN: RunSummary = makeRun({
  run_id: "W-1",
  task: "S-00004a",
  kind: "worker",
  tier: "orchestrator",
  connection: "deepseek",
  model: "deepseek-v4-flash",
  cwd: "/workspace",
  status: "done",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: "2026-10-20T11:00:00Z",
  parent: null,
  effective_status: "done",
  elapsed_s: 3600,
  now: null,
  cost_usd: null,
  num_turns: null,
});

const PROJECTS: ProjectCard[] = [
  { id: "alpha-111111", name: "alpha", path: "/w/alpha", available: true },
  { id: "beta-222222", name: "beta", path: "/w/beta", available: true },
  { id: "gamma-333333", name: "gamma", path: "/w/gamma", available: true },
];

/** The bit of `EventSource` the feed uses: `onopen`, `onerror` and one named event. */
class FakeEventSource {
  static last: FakeEventSource | null = null;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners: Record<string, ((event: MessageEvent) => void)[]> = {};

  url: string;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.last = this;
    queueMicrotask(() => this.onopen?.());
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners[type] = [...(this.listeners[type] ?? []), listener];
  }

  close() {
    // nothing to release
  }

  emit(type: string, payload: unknown) {
    const event = { data: JSON.stringify(payload) } as MessageEvent;
    (this.listeners[type] ?? []).forEach((listener) => listener(event));
  }
}

let calls: string[];

beforeEach(() => {
  calls = [];
  vi.useFakeTimers();
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    value: "visible",
  });
  window.localStorage.clear();
  window.history.pushState(null, "", "/");
  resetProjectId();
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    media: "",
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }) as unknown as typeof window.matchMedia;
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      if (url === "/api/context/scan") {
        return Promise.resolve(json(EMPTY_CONTEXT_SCAN));
      }
      if (url.startsWith("/api/health"))
        return Promise.resolve(json({ status: "ok" }));
      if (url.startsWith("/api/project"))
        return Promise.resolve(json({ name: "alpha", repos: [] }));
      if (url === "/api/projects") return Promise.resolve(json(PROJECTS));
      if (url === "/api/app-settings") {
        return Promise.resolve(json({ language: "en", user_name: "Ada" }));
      }
      if (url === "/api/me") return Promise.resolve(json({ name: "Ada" }));
      if (url === "/api/usage")
        return Promise.resolve(json({ connections: [] }));
      if (url === "/api/runs") return Promise.resolve(json([RUN]));
      if (url === "/api/connections") return Promise.resolve(json([]));
      if (url === "/api/todos")
        return Promise.resolve(json({ next: [], doing: [], done: [] }));
      return Promise.resolve(json([]));
    })
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.history.pushState(null, "", "/");
  FakeEventSource.last = null;
});

async function idle(
  mount: () => void,
  seconds: number
): Promise<Record<string, number>> {
  mount();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
    FakeEventSource.last?.emit("projects", {
      projects: {
        [currentProjectId() ?? ""]: {
          running: 0,
          needs_you: 0,
          runs: "digest-1",
        },
      },
    });
    await vi.advanceTimersByTimeAsync(5000);
  });
  calls.length = 0;
  await act(async () => {
    await vi.advanceTimersByTimeAsync(seconds * 1000);
  });
  const byPath: Record<string, number> = {};
  calls
    .filter((url) => !url.startsWith("/api/events"))
    .forEach((url) => {
      const key = url.split("?")[0];
      byPath[key] = (byPath[key] ?? 0) + 1;
    });
  return byPath;
}

function total(counted: Record<string, number>): number {
  return Object.values(counted).reduce((sum, value) => sum + value, 0);
}

describe("idle requests in one window (shell + one active frame)", () => {
  it("a project frame with an open session asks for the run list once a minute at most", async () => {
    window.history.replaceState(null, "", "/p/alpha-111111/s/W-1");
    resetProjectId();
    calls = [];
    calls.length = 0;
    const counted = await idle(() => renderApp(), 60);

    expect(counted["/api/health"] ?? 0).toBe(0);
    expect(counted["/api/p/alpha-111111/runs"] ?? 0).toBeLessThanOrEqual(1);
    expect(total(counted)).toBeLessThanOrEqual(2);
  });

  it("the shell with three open tabs asks almost nothing", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111", "beta-222222", "gamma-333333"])
    );
    window.history.pushState(null, "", "/p/alpha-111111");
    const counted = await idle(() => renderShell(), 60);

    expect(total(counted)).toBeLessThanOrEqual(1);
  });

  it("a frame in a background browser tab asks for nothing", async () => {
    window.history.replaceState(null, "", "/p/alpha-111111/s/W-1");
    resetProjectId();
    renderApp();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "hidden",
      });
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(1000);
    });
    calls.length = 0;

    await act(async () => {
      await vi.advanceTimersByTimeAsync(120_000);
      FakeEventSource.last?.emit("projects", {
        projects: {
          [currentProjectId() ?? ""]: {
            running: 1,
            needs_you: 0,
            runs: "digest-2",
          },
        },
      });
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(calls.filter((url) => url.startsWith("/api/"))).toEqual([]);
  });
});
