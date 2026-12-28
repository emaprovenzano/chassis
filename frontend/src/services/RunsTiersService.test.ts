import { describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  EARLIER_ORCHESTRATOR_LIMIT,
  buildOrchestratorLists,
  buildSidebarLists,
  idleLimits,
  buildRecap,
  groupOrchestrators,
  orchestratorColor,
  orchestratorColorIndex,
} from "./RunsTiersService";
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

function started(hour: number, minute = 0): string {
  return `2026-10-20T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00Z`;
}

describe("orchestrator lists", () => {
  const closed = { status: "done", effective_status: "done" } as const;

  it("puts idle external sessions without a live pid in Earlier, not Active", () => {
    const lists = buildOrchestratorLists([
      run({
        run_id: "E-dead",
        kind: "external",
        tier: "orchestrator",
        status: "idle",
        external_pid: null,
      }),
      run({
        run_id: "E-live",
        kind: "external",
        tier: "orchestrator",
        status: "idle",
        external_pid: 4242,
      }),
      run({
        run_id: "E-run",
        kind: "external",
        tier: "orchestrator",
        status: "running",
        effective_status: "running",
      }),
      run({
        run_id: "S-idle",
        kind: "session",
        tier: "orchestrator",
        status: "idle",
      }),
    ]);
    expect(lists.active.map((item) => item.run_id).sort()).toEqual([
      "E-live",
      "E-run",
      "S-idle",
    ]);
    expect(lists.earlier.map((item) => item.run_id)).toEqual(["E-dead"]);
  });

  it("shows at most 5 closed orchestrators, newest first", () => {
    const runs = Array.from({ length: 8 }, (_, index) =>
      run({
        run_id: `O-${index + 1}`,
        tier: "orchestrator",
        started_at: started(index + 1),
        ...closed,
      })
    );
    runs.push(
      run({
        run_id: "O-live",
        tier: "orchestrator",
        started_at: started(0),
        status: "running",
        effective_status: "running",
      })
    );
    const lists = buildOrchestratorLists(runs);
    expect(lists.active.map((item) => item.run_id)).toEqual(["O-live"]);
    expect(lists.earlier).toHaveLength(EARLIER_ORCHESTRATOR_LIMIT);
    expect(lists.earlier.map((item) => item.run_id)).toEqual([
      "O-8",
      "O-7",
      "O-6",
      "O-5",
      "O-4",
    ]);
  });

  it("never lists sub-shells", () => {
    const lists = buildOrchestratorLists([
      run({ run_id: "O-1", tier: "orchestrator" }),
      run({ run_id: "W-1", tier: "subshell", parent: "O-1" }),
    ]);
    expect(
      [...lists.active, ...lists.earlier].map((item) => item.run_id)
    ).toEqual(["O-1"]);
  });
});

describe("memflush runs (written by older versions)", () => {
  const flush = run({ run_id: "M-1", kind: "memflush", status: "done" });

  it("are not orchestrators or recap entries", () => {
    const runs = [run({ run_id: "O-1", tier: "orchestrator" }), flush];
    expect(
      buildOrchestratorLists(runs).active.map((item) => item.run_id)
    ).toEqual(["O-1"]);
    const recap = buildRecap(runs);
    expect([...recap.workers, ...recap.others]).toHaveLength(0);
  });
});

describe("recap", () => {
  it("groups every sub-shell under its orchestrator, newest first", () => {
    const recap = buildRecap([
      run({ run_id: "O-1", tier: "orchestrator", started_at: started(1) }),
      run({
        run_id: "O-2",
        tier: "orchestrator",
        started_at: started(2),
        status: "done",
        effective_status: "done",
      }),
      run({
        run_id: "S-1",
        tier: "subshell",
        parent: "O-1",
        started_at: started(3),
      }),
      run({
        run_id: "S-2",
        tier: "subshell",
        parent: "S-1",
        started_at: started(4),
      }),
      run({ run_id: "S-3", tier: "subshell", started_at: started(5) }),
    ]);
    expect(recap.groups.map((group) => group.orchestrator.run_id)).toEqual([
      "O-2",
      "O-1",
    ]);
    expect(recap.groups[1].subShells.map((item) => item.run_id)).toEqual([
      "S-2",
      "S-1",
    ]);
    expect(recap.groups[0].subShells).toEqual([]);
    expect(recap.workers.map((item) => item.run_id)).toEqual(["S-3"]);
    expect(recap.others).toEqual([]);
  });

  it("keeps what is not a worker session out of the workers", () => {
    const recap = buildRecap([
      run({ run_id: "W-1", tier: "subshell", started_at: started(1) }),
      run({
        run_id: "X-1",
        kind: "external",
        tier: "subshell",
        started_at: started(2),
      }),
      run({
        run_id: "R-1",
        tier: "subshell",
        session_kind: "reasoning",
        started_at: started(3),
      }),
    ]);
    expect(recap.workers.map((item) => item.run_id)).toEqual(["W-1"]);
    expect(recap.others.map((item) => item.run_id)).toEqual(["R-1", "X-1"]);
  });
});

describe("orchestrator colors", () => {
  it("maps a run id to a stable palette slot", () => {
    const index = orchestratorColorIndex("S-20261020-134917-928d");
    expect(index).toBeGreaterThanOrEqual(1);
    expect(index).toBeLessThanOrEqual(6);
    expect(orchestratorColorIndex("S-20261020-134917-928d")).toBe(index);
    expect(orchestratorColor("S-20261020-134917-928d")).toBe(
      `var(--orch-${index})`
    );
    expect(orchestratorColor("")).toBe(orchestratorColor(""));
  });
});

describe("groupOrchestrators", () => {
  it("moves waiting orchestrators to Needs you and keeps the rest in order", () => {
    const lists = buildOrchestratorLists([
      run({
        run_id: "S-work",
        tier: "orchestrator",
        status: "running",
        effective_status: "running",
        started_at: started(11),
      }),
      run({
        run_id: "S-ask",
        tier: "orchestrator",
        status: "waiting_approval",
        effective_status: "waiting_approval",
        started_at: started(9),
      }),
      run({
        run_id: "S-old",
        tier: "orchestrator",
        status: "done",
        effective_status: "done",
        started_at: started(8),
      }),
    ]);
    const groups = groupOrchestrators(lists);
    expect(groups.needs.map((item) => item.run_id)).toEqual(["S-ask"]);
    expect(groups.working.map((item) => item.run_id)).toEqual(["S-work"]);
    expect(groups.earlier.map((item) => item.run_id)).toEqual(["S-old"]);
  });

  it("leaves Needs you empty when nothing waits", () => {
    const groups = groupOrchestrators(
      buildOrchestratorLists([
        run({
          run_id: "S-1",
          tier: "orchestrator",
          status: "running",
          effective_status: "running",
        }),
      ])
    );
    expect(groups.needs).toEqual([]);
  });

  it("puts an external session whose turn ended under Needs you", () => {
    const groups = groupOrchestrators(
      buildOrchestratorLists([
        run({
          run_id: "cc-1",
          kind: "external",
          tier: "orchestrator",
          status: "idle",
          external_pid: 4242,
          awaiting_reply: true,
        }),
        run({
          run_id: "S-1",
          tier: "orchestrator",
          status: "running",
          effective_status: "running",
        }),
      ])
    );
    expect(groups.needs.map((item) => item.run_id)).toEqual(["cc-1"]);
    expect(groups.working.map((item) => item.run_id)).toEqual(["S-1"]);
  });
});

describe("sidebar sections", () => {
  const base = {
    task: "x",
    tier: "subshell" as const,
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    parent: null as string | null,
    connection: "claude-pro",
    model: "sonnet",
    cwd: "/w",
    status: "idle",
    ended_at: null,
    now: null,
    cost_usd: null,
    num_turns: null,
    elapsed_s: 0,
  };

  const now = Date.parse("2026-10-20T10:10:00Z");

  it("puts open parentless workers in their own list and never lists a hidden run", () => {
    const lists = buildSidebarLists(
      [
        makeRun({
          ...base,
          run_id: "R-1",
          kind: "session",
          session_kind: "reasoning",
          tier: "orchestrator" as const,
          effective_status: "idle",
        }),
        makeRun({
          ...base,
          run_id: "W-1",
          kind: "session",
          session_kind: "worker",
          effective_status: "idle",
        }),
        makeRun({
          ...base,
          run_id: "W-2",
          kind: "session",
          session_kind: "worker",
          effective_status: "idle",
          parent: "R-1",
        }),
        makeRun({
          ...base,
          run_id: "D-1",
          kind: "session",
          session_kind: "worker",
          hidden: true,
          effective_status: "idle",
        }),
      ],
      now
    );

    expect(lists.orchestratorWorking.map((run) => run.run_id)).toEqual(["R-1"]);
    expect(lists.workers.map((run) => run.run_id)).toEqual(["W-1"]);
    expect(lists.recent).toEqual([]);
  });

  it("keeps a closed session in its section until its idle time has passed", () => {
    const orchestrator = {
      ...base,
      kind: "session",
      tier: "orchestrator" as const,
      session_kind: "reasoning" as const,
      status: "done",
      effective_status: "done" as const,
    };
    const worker = {
      ...base,
      kind: "session",
      session_kind: "worker" as const,
      status: "done",
      effective_status: "done" as const,
    };
    const runs = [
      makeRun({
        ...orchestrator,
        run_id: "R-1",
        last_active_at: "2026-10-20T10:00:00Z",
      }),
      makeRun({
        ...worker,
        run_id: "W-1",
        last_active_at: "2026-10-20T10:00:00Z",
      }),
    ];
    const soon = buildSidebarLists(runs, Date.parse("2026-10-20T10:20:00Z"));
    expect(soon.orchestratorWorking.map((run) => run.run_id)).toEqual(["R-1"]);
    expect(soon.workers.map((run) => run.run_id)).toEqual(["W-1"]);

    // a worker leaves after 30 min, an orchestrator after 12 h; latest activity first
    const later = buildSidebarLists(runs, Date.parse("2026-10-20T10:31:00Z"));
    expect(later.workers).toEqual([]);
    expect(later.recent.map((run) => run.run_id)).toEqual(["W-1"]);
    const nextDay = buildSidebarLists(runs, Date.parse("2026-10-20T22:01:00Z"));
    expect(nextDay.orchestratorWorking).toEqual([]);
    expect(nextDay.recent.map((run) => run.run_id)).toEqual(["R-1", "W-1"]);

    // The limits come from the server (seconds): a shorter worker limit moves it earlier.
    const sent = buildSidebarLists(
      runs,
      Date.parse("2026-10-20T10:20:00Z"),
      undefined,
      idleLimits({ orchestrator: 12 * 3600, worker: 10 * 60 })
    );
    expect(sent.workers.length).toBe(0);
  });

  it("an archived session goes to Recenti at once; a working one never leaves by time", () => {
    const lists = buildSidebarLists(
      [
        makeRun({
          ...base,
          run_id: "R-archived",
          kind: "session",
          tier: "orchestrator" as const,
          archived: true,
          status: "done",
          effective_status: "done",
          last_active_at: "2026-10-20T10:09:00Z",
        }),
        makeRun({
          ...base,
          run_id: "R-busy",
          kind: "session",
          tier: "orchestrator" as const,
          status: "running",
          effective_status: "running",
          last_active_at: "2026-10-18T10:00:00Z",
        }),
      ],
      now
    );
    expect(lists.orchestratorWorking.map((run) => run.run_id)).toEqual([
      "R-busy",
    ]);
    expect(lists.recent.map((run) => run.run_id)).toEqual(["R-archived"]);
  });

  it("lists at most five sessions under Recenti", () => {
    const runs = Array.from({ length: 7 }, (_, index) =>
      makeRun({
        ...base,
        run_id: `W-${index}`,
        kind: "session",
        session_kind: "worker",
        archived: true,
        last_active_at: `2026-10-20T0${index}:00:00Z`,
      })
    );
    const lists = buildSidebarLists(runs, now);
    expect(lists.recent.map((run) => run.run_id)).toEqual([
      "W-6",
      "W-5",
      "W-4",
      "W-3",
      "W-2",
    ]);
  });

  it("treats an old session without a kind as a parentless worker", () => {
    const lists = buildSidebarLists(
      [
        makeRun({
          ...base,
          run_id: "S-1",
          kind: "session",
          effective_status: "idle",
        }),
      ],
      now
    );
    expect(lists.workers.map((run) => run.run_id)).toEqual(["S-1"]);
  });
});
