// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import SessionsPanel from "./SessionsPanel";
import { orchestratorColor } from "@/services/RunsTiersService";
import { makeRun } from "@/testing/runs";

// The sidebar sections age by the clock: the fixtures are from 2026-10-20.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-20T10:05:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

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

function started(hour: number, minute = 0): string {
  return `2026-10-20T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00Z`;
}

function renderPanel(runs: RunSummary[]) {
  return render(
    <SessionsPanel
      runs={runs}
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

function rowOf(title: string): HTMLElement {
  const rows = Array.from(document.querySelectorAll<HTMLElement>(".list-row"));
  const row = rows.find(
    (candidate) => candidate.querySelector(".l1 > .t")?.textContent === title
  );
  if (!row) {
    throw new Error(`row not found: ${title}`);
  }
  return row;
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
});

describe("sidebar tiers", () => {
  it("lists the sections on top and at most 5 sessions under Recent, by title only", () => {
    const archived = Array.from({ length: 7 }, (_, index) =>
      run({
        run_id: `O-${index + 1}`,
        title: `Orch ${index + 1}`,
        tier: "orchestrator",
        status: "done",
        effective_status: "done",
        archived: true,
        started_at: started(index + 1),
      })
    );
    const live = run({
      run_id: "O-live",
      title: "Live",
      tier: "orchestrator",
      started_at: started(0),
    });

    renderPanel([...archived, live]);

    expect(screen.getByText("Lead · 1")).toBeTruthy();
    expect(screen.getByText("Worker · 0")).toBeTruthy();
    expect(screen.getByText("Recent")).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    expect(screen.queryByText("Orch 1")).toBeNull();
    expect(screen.queryByText("Orch 2")).toBeNull();
    const recent = rowOf("Orch 7");
    expect(recent.closest(".sessions-recent")).toBeTruthy();
    expect(recent.querySelector(".t")?.textContent).toBe("Orch 7");
    expect(recent.querySelector(".sessions-recent__time")?.textContent).toMatch(
      /ago$/
    ); // time of last activity, no model or state
    expect(screen.getByText("Orch 3")).toBeTruthy();
  });

  it("has an All button and no sub-shell or subagent rows", () => {
    const onShowRecap = vi.fn();
    render(
      <SessionsPanel
        runs={[
          run({
            run_id: "O-1",
            title: "Orch One",
            tier: "orchestrator",
            subagents: [
              {
                tool_use_id: "tu-1",
                name: "Explore",
                description: "x",
                status: "running",
                started_seq: 1,
              },
            ],
          }),
          run({
            run_id: "S-1",
            title: "Shell A",
            tier: "subshell",
            parent: "O-1",
          }),
        ]}
        loading={false}
        fetchedAt={Date.now()}
        selectedId={null}
        onSelectRun={vi.fn()}
        error={null}
        connections={[]}
        connectionsLoading={false}
        connectionsError={null}
        onSessionCreated={vi.fn()}
        onShowRecap={onShowRecap}
      />
    );

    expect(document.querySelectorAll(".list-row")).toHaveLength(1);
    expect(screen.queryByText("Shell A")).toBeNull();
    expect(screen.queryByText("Explore")).toBeNull();
    expect(screen.getByText("Worker · 0")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All →" }));
    expect(onShowRecap).toHaveBeenCalledTimes(1);
  });

  it("says the state of every orchestrator row in words", () => {
    renderPanel([
      run({
        run_id: "O-1",
        title: "Live",
        tier: "orchestrator",
        status: "running",
        effective_status: "running",
        started_at: started(2),
      }),
      run({
        run_id: "O-2",
        title: "Finished",
        tier: "orchestrator",
        status: "done",
        effective_status: "done",
        started_at: started(1),
      }),
      run({
        run_id: "O-3",
        title: "Waiting",
        tier: "orchestrator",
        status: "waiting_approval",
        effective_status: "waiting_approval",
        started_at: started(3),
      }),
    ]);

    // every row says its state in words
    expect(within(rowOf("Live")).getByText("Working")).toBeTruthy();
    expect(within(rowOf("Waiting")).getByText("Approval")).toBeTruthy();
    expect(within(rowOf("Finished")).getByText("Closed")).toBeTruthy();
  });

  it("colors orchestrator dots", () => {
    renderPanel([
      run({ run_id: "O-1", title: "Orch One", tier: "orchestrator" }),
    ]);
    expect(
      rowOf("Orch One").querySelector(".odot")?.getAttribute("style")
    ).toContain(`--oc: ${orchestratorColor("O-1")}`);
  });
});
