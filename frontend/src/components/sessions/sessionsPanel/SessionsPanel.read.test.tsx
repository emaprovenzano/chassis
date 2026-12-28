// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import SessionsPanel from "./SessionsPanel";
import { resetTurnReadCache } from "@/services/RunsTurnReadService";
import { makeRun } from "@/testing/runs";

// The sidebar sections age by the clock: the fixtures are from 2026-10-20.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-20T10:05:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

/** "Tocca a te": the chip on the waiting row, and the menu entry that clears it. */

const WAITING: RunSummary = makeRun({
  run_id: "S-1",
  task: "S-00042",
  kind: "session",
  tier: "orchestrator",
  connection: "claude-pro",
  model: "sonnet",
  cwd: "/workspace",
  status: "idle",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "idle",
  elapsed_s: 10,
  now: null,
  cost_usd: null,
  num_turns: 2,
  awaiting_reply: true,
  last_result_seq: 7,
});

function renderPanel(): void {
  render(
    <SessionsPanel
      runs={[WAITING]}
      loading={false}
      fetchedAt={Date.now()}
      selectedId={null}
      onSelectRun={vi.fn()}
      error={null}
      connections={[]}
      connectionsLoading={false}
      connectionsError={null}
      onSessionCreated={vi.fn()}
    />
  );
}

beforeEach(() => {
  window.localStorage.clear();
  resetTurnReadCache();
});

afterEach(() => cleanup());

describe("your turn", () => {
  it("marks the waiting row, and only that one", () => {
    renderPanel();
    expect(screen.getAllByText("Your turn")).toHaveLength(1);
  });

  it('"Mark as read" clears the chip without opening the session', () => {
    const select = vi.fn();
    render(
      <SessionsPanel
        runs={[WAITING]}
        loading={false}
        fetchedAt={Date.now()}
        selectedId={null}
        onSelectRun={select}
        error={null}
        connections={[]}
        connectionsLoading={false}
        connectionsError={null}
        onSessionCreated={vi.fn()}
      />
    );

    fireEvent.contextMenu(document.querySelector(".list-row") as HTMLElement);

    fireEvent.click(screen.getByRole("menuitem", { name: "Mark as read" }));

    expect(select).not.toHaveBeenCalled();
    expect(screen.queryByText("Your turn")).toBeNull();
    expect(
      JSON.parse(window.localStorage.getItem("chassis.turnRead") ?? "{}")
    ).toEqual({
      "S-1": "seq:7",
    });
  });
});
