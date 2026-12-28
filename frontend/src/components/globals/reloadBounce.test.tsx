// @vitest-environment jsdom
import { act, cleanup, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectCard, RunSummary } from "@/globals/ts/types/ResInterfaces";
import { currentProjectId, resetProjectId } from "@/services/RouteService";
import { renderApp, renderShell } from "@/testing/renderRoute";
import { makeRun } from "@/testing/runs";

/**
 * The F5 "bounce": on a reload the empty state showed first and the data after.
 * The server answers /runs and /projects late here; until then the screen may say "loading" but
 * never "no sessions", "session not found" or "no projects".
 */

const EMPTY_STATES = [
  "No sessions yet",
  "Session not found",
  "No projects yet",
];

const RUN: RunSummary = makeRun({ run_id: "S-1", task: "session" });
const PROJECTS: ProjectCard[] = [
  { id: "alpha-111111", name: "alpha", path: "/w/alpha", available: true },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

let release: () => void;
let late: Promise<void>;
/** The answer of /runs once released: the list, or a server error. */
let runsAnswer: () => Response;

beforeEach(() => {
  late = new Promise((resolve) => {
    release = resolve;
  });
  runsAnswer = () => json([RUN]);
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
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/runs")) {
        await late;
        return runsAnswer();
      }
      if (url === "/api/projects") {
        await late;
        return json(PROJECTS);
      }
      if (url.startsWith("/api/health")) return json({ status: "ok" });
      if (url.endsWith("/api/project"))
        return json({ name: "alpha", repos: [] });
      if (url.endsWith("/context/scan"))
        return json({ little: false, items: [], sources: [] });
      if (url.endsWith("/memory-sync")) return json({ user: {}, projects: {} });
      if (url.endsWith("/todos"))
        return json({ next: [], doing: [], done: [] });
      if (url.endsWith("/connections")) return json([]);
      if (url.includes("/history"))
        return json({ events: [], next_cursor: null });
      return json([]);
    })
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState(null, "", "/");
});

/** The window a frame has: the project is in the URL when it loads, the router sees what is inside. */
function inFrame(path: string): void {
  window.history.replaceState(null, "", `/p/alpha-111111${path}`);
  resetProjectId();
  currentProjectId();
  window.history.replaceState(null, "", path);
}

function emptyStatesShown(): string[] {
  const text = document.body.textContent ?? "";
  return EMPTY_STATES.filter((phrase) => text.includes(phrase));
}

async function sampleUntilLoaded(): Promise<string[]> {
  const seen = emptyStatesShown();
  const observer = new MutationObserver(() => seen.push(...emptyStatesShown()));
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
  });
  try {
    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        expect.stringMatching(/\/(runs|projects)$/),
        expect.anything()
      )
    );
  } finally {
    observer.disconnect();
  }
  await act(async () => {
    release();
    await late;
  });
  return seen;
}

describe("reload shows a loading state, never the empty state first", () => {
  it("a project frame on a session", async () => {
    inFrame("/s/S-1");
    renderApp();
    expect(await sampleUntilLoaded()).toEqual([]);
  });

  it("a project frame on its home (the session list)", async () => {
    inFrame("/");
    renderApp();
    expect(await sampleUntilLoaded()).toEqual([]);
  });

  it("a project frame whose first list request failed (a list that never loaded is not an empty one)", async () => {
    runsAnswer = () => new Response("boom", { status: 500 });
    inFrame("/");
    renderApp();
    await sampleUntilLoaded(); // the answer (a failure) has arrived by now
    expect(emptyStatesShown()).toEqual([]);
  });

  it("the projects home of the shell", async () => {
    renderShell();
    expect(await sampleUntilLoaded()).toEqual([]);
  });
});
