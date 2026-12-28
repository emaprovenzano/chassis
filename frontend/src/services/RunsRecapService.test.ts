import { describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { filterRecap, recapBucket, recapCounts } from "./RunsRecapService";
import type { RecapGroup } from "./RunsTiersService";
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
    tier: "orchestrator",
    ...overrides,
  });
}

const waiting = run({
  run_id: "A",
  title: "Refactor footer",
  status: "waiting_approval",
  effective_status: "waiting_approval",
});
const active = run({
  run_id: "B",
  title: "Fix resizer",
  status: "running",
  effective_status: "running",
});
const closed = run({
  run_id: "C",
  title: "Persist drafts",
  status: "done",
  effective_status: "done",
});
const groups: RecapGroup[] = [
  { orchestrator: waiting, subShells: [] },
  {
    orchestrator: active,
    subShells: [
      run({ run_id: "W", title: "Spec review", tier: "subshell", parent: "B" }),
    ],
  },
  { orchestrator: closed, subShells: [] },
];

describe("recap filter", () => {
  it("buckets by status", () => {
    expect(groups.map(recapBucket)).toEqual(["needs", "active", "closed"]);
  });

  it("filters by status", () => {
    expect(
      filterRecap(groups, "", "needs").map((g) => g.orchestrator.run_id)
    ).toEqual(["A"]);
    expect(
      filterRecap(groups, "", "closed").map((g) => g.orchestrator.run_id)
    ).toEqual(["C"]);
    expect(filterRecap(groups, "", "all")).toHaveLength(3);
  });

  it("matches the text on the session or on a sub-shell, case-insensitive", () => {
    expect(
      filterRecap(groups, "RESIZER", "all").map((g) => g.orchestrator.run_id)
    ).toEqual(["B"]);
    expect(
      filterRecap(groups, "spec review", "all").map(
        (g) => g.orchestrator.run_id
      )
    ).toEqual(["B"]);
    expect(filterRecap(groups, "nothing", "all")).toEqual([]);
  });

  it("counts per chip honouring the text only", () => {
    expect(recapCounts(groups, "")).toEqual({
      all: 3,
      needs: 1,
      active: 1,
      closed: 1,
    });
    expect(recapCounts(groups, "persist")).toEqual({
      all: 1,
      needs: 0,
      active: 0,
      closed: 1,
    });
  });
});
