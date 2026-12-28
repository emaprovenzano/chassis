// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { parseLocation } from "@/utils/UrlStateUtils";
import { splitPath } from "@/services/RouteService";
import { renderApp } from "@/testing/renderRoute";
import { makeRun } from "@/testing/runs";
import { EMPTY_CONTEXT_SCAN } from "@/testing/context";

/**
 * The URL is now the state. These tests pin what
 * must not change — the URL formats of the previous releases (saved tabs, bookmarks, links in
 * chat messages, the `chassis.tabPaths` entries) and Back/Forward.
 */

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function run(runId: string, task: string): RunSummary {
  return makeRun({
    run_id: runId,
    task,
    kind: "worker",
    tier: "orchestrator",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "running",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: 1,
    ended_at: null,
    parent: null,
    effective_status: "running",
    elapsed_s: 10,
    now: null,
    cost_usd: null,
    num_turns: null,
  });
}

function stub(runs: RunSummary[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/context/scan") {
        return Promise.resolve(json(EMPTY_CONTEXT_SCAN));
      }
      if (url.startsWith("/api/health"))
        return Promise.resolve(json({ status: "ok" }));
      if (url.startsWith("/api/project"))
        return Promise.resolve(json({ name: "chassis", repos: [] }));
      if (url === "/api/me") return Promise.resolve(json({ name: "ada" }));
      if (url === "/api/usage")
        return Promise.resolve(json({ connections: [] }));
      if (url === "/api/runs") return Promise.resolve(json(runs));
      if (url === "/api/todos")
        return Promise.resolve(json({ next: [], doing: [], done: [] }));
      return Promise.resolve(json([]));
    })
  );
}

/** Every URL form of the previous releases, with the project prefix and without. */
const OLD_URLS: Array<[string, Record<string, unknown>]> = [
  ["/", { runId: null, viewer: null, recap: false }],
  ["/s/20261020-100000-S-00001", { runId: "20261020-100000-S-00001" }],
  [
    "/s/20261020-100000-S-00001?tab=files",
    { runId: "20261020-100000-S-00001", tab: "files" },
  ],
  [
    "/s/20261020-100000-S-00001?rp=1&pm=diff&dr=api&dh=main",
    { runId: "20261020-100000-S-00001" }, // the right panel modes are gone: the parameters are ignored
  ],
  [
    "/file/src/App.tsx?tab=files&s=20261020-100000-S-00001",
    {
      viewer: { kind: "file", path: "src/App.tsx" },
      runId: "20261020-100000-S-00001",
    },
  ],
  [
    "/memory/preferences.md",
    { viewer: { kind: "memory", path: "preferences.md" } },
  ],
  ["/recap", { recap: true }],
  [
    "/recap?br=1&s=20261020-100000-S-00001",
    { recap: true, backToRecap: true, runId: "20261020-100000-S-00001" },
  ],
  [
    "/todo/push-the-first-thing/start?ro=code&mo=sonnet",
    {
      todoStart: {
        id: "push-the-first-thing",
        kind: "worker",
        model: "sonnet",
        effort: "default",
      },
    },
  ],
  ["/s/run-with-space?pr=panel-run", { runId: "run-with-space" }],
];

beforeEach(() => {
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    value: "visible",
  });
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
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("old URLs keep their meaning", () => {
  it.each(OLD_URLS)("parses %s", (hash, expected) => {
    expect(parseLocation(splitPath(hash).path)).toMatchObject(expected);
  });

  it.each(OLD_URLS)("opens %s without normalising it", async (hash) => {
    stub([run("20261020-100000-S-00001", "S-00001")]);
    window.history.replaceState(null, "", hash);
    renderApp();

    expect(window.location.pathname + window.location.search).toBe(hash);
  });

  it("a link to a session opens that session", async () => {
    stub([run("W-1", "S-00004a")]);
    window.history.replaceState(null, "", "/s/W-1");
    renderApp();

    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
  });
});

describe("history", () => {
  it("Back returns to the previous session", async () => {
    stub([run("W-1", "S-00004a"), run("W-2", "S-00005b")]);
    window.history.replaceState(null, "", "/s/W-1");
    renderApp();
    await screen.findByRole("heading", { name: "S-00004a" });

    fireEvent.click(screen.getByRole("option", { name: /S-00005b/ }));
    await screen.findByRole("heading", { name: "S-00005b" });
    expect(window.location.pathname + window.location.search).toBe("/s/W-2");

    await act(async () => {
      window.history.back();
    });

    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/s/W-1");
  });
});

describe("New session", () => {
  it("opens the form on the first click from a session, and the session on the first click back", async () => {
    stub([run("W-1", "S-00004a")]);
    window.history.replaceState(null, "", "/s/W-1");
    renderApp();
    await screen.findByRole("heading", { name: "S-00004a" });

    fireEvent.click(screen.getByRole("button", { name: /New session/ }));
    expect(
      await screen.findByText("what are we working on today?")
    ).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/");

    fireEvent.click(screen.getByRole("option", { name: /S-00004a/ }));
    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/s/W-1");
  });
});
