// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { EMPTY_TREE } from "@/utils/TreeUtils";
import { resetSeenCache } from "@/services/RunsUnreadService";
import Sidebar from "./Sidebar";
import { makeRun } from "@/testing/runs";

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: overrides.run_id,
    kind: "session",
    connection: "claude-pro",
    model: "opus",
    cwd: "/workspace",
    status: "idle",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "idle",
    elapsed_s: 0,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...overrides,
  });
}

function renderSidebar(runs: RunSummary[]) {
  return render(
    <Sidebar
      width={320}
      onOpenUsage={vi.fn()}
      onOpenChannels={vi.fn()}
      onOpenMemory={vi.fn()}
      onOpenSettings={vi.fn()}
      activeTab="sessions"
      onSelectTab={vi.fn()}
      sessions={{
        runs,
        loading: false,
        fetchedAt: Date.now(),
        selectedId: null,
        onSelectRun: vi.fn(),
        error: null,
        connections: [],
        connectionsLoading: false,
        connectionsError: null,
        onSessionCreated: vi.fn(),
      }}
      files={{
        tree: {
          state: EMPTY_TREE,
          repos: [],
          error: null,
          toggle: vi.fn(),
          crawl: vi.fn(),
          reload: vi.fn().mockResolvedValue(undefined),
          reloading: false,
        },
        selectedPath: null,
        onOpenFile: vi.fn(),
      }}
    />
  );
}

function sessionsBadge(): Element | null {
  return screen.getByRole("tab", { name: /Sessions/ }).querySelector(".n");
}

beforeEach(() => {
  window.localStorage.clear();
  resetSeenCache();
});

afterEach(() => {
  cleanup();
});

describe("Sessions tab", () => {
  it("shows no badge, even when sessions need attention", () => {
    renderSidebar([
      run({
        run_id: "S-1",
        status: "waiting_approval",
        effective_status: "waiting_approval",
      }),
      run({ run_id: "S-2", last_result_seq: 4 }),
    ]);
    expect(sessionsBadge()).toBeNull();
  });
});

describe("tabs and footer", () => {
  it("has only Sessions and Files tabs, and Channels, Memory and Settings in the footer", () => {
    renderSidebar([]);
    expect(
      screen.getAllByRole("tab").map((tab) => tab.textContent?.trim())
    ).toEqual(["Sessions", "Files"]);
    expect(screen.getByRole("button", { name: /Channels/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Memory/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Settings/ })).toBeTruthy();
  });
});
