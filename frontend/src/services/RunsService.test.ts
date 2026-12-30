import { describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  isActiveStatus,
  isRunActive,
  mergeOptimistic,
  needsYou,
  OPTIMISTIC_KEEP_MS,
  forgetRuns,
  updateRun,
  upsertRun,
} from "./RunsService";
import { store } from "@/redux/config/store";
import { makeRun } from "@/testing/runs";

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: "S-00001",
    kind: "worker",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "done",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "done",
    elapsed_s: 10,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...overrides,
  });
}

describe("activity", () => {
  it("treats idle as an active status", () => {
    expect(isActiveStatus("idle")).toBe(true);
    expect(isActiveStatus("done")).toBe(false);
    expect(isActiveStatus("error")).toBe(false);
    expect(isActiveStatus("lost")).toBe(false);
  });

  it("keeps idle chassis sessions with an engine active and closes restored ones", () => {
    expect(
      isRunActive(
        run({
          run_id: "a",
          kind: "session",
          status: "idle",
          effective_status: "idle",
        })
      )
    ).toBe(true);
    expect(
      isRunActive(
        run({
          run_id: "b",
          kind: "session",
          status: "idle",
          effective_status: "idle",
          live: false,
        })
      )
    ).toBe(false);
    expect(
      isRunActive(
        run({
          run_id: "b2",
          kind: "session",
          status: "idle",
          effective_status: "idle",
          live: true,
        })
      )
    ).toBe(true);
    expect(isRunActive(run({ run_id: "c", kind: "session" }))).toBe(false);
  });

  it("marks an idle session with a question as needing you, not a running one", () => {
    const question = {
      id: "q-1",
      asked_at: "2026-12-30T10:00:00Z",
      questions: [],
    };
    expect(needsYou(run({ run_id: "q-idle", question }))).toBe(true);
    expect(
      needsYou(
        run({
          run_id: "q-running",
          status: "running",
          effective_status: "running",
          question,
        })
      )
    ).toBe(false);
  });

  it("closes an idle external run without a live pid", () => {
    const idle = {
      kind: "external",
      status: "idle",
      effective_status: "idle",
    } as const;
    expect(isRunActive(run({ run_id: "e1", ...idle }))).toBe(false);
    expect(
      isRunActive(run({ run_id: "e2", ...idle, external_pid: null }))
    ).toBe(false);
    expect(isRunActive(run({ run_id: "e3", ...idle, external_pid: 123 }))).toBe(
      true
    );
    expect(
      isRunActive(
        run({
          run_id: "e4",
          kind: "external",
          status: "running",
          effective_status: "running",
        })
      )
    ).toBe(true);
  });
});

function runWithId(id: string): RunSummary {
  return { run_id: id } as RunSummary;
}

it("keeps a session just created when a list read before it arrives", () => {
  const optimistic = new Map([["S-new", 1000]]);
  const merged = mergeOptimistic([], [runWithId("S-new")], optimistic, 2000);
  expect(merged.map((item: RunSummary) => item.run_id)).toEqual(["S-new"]);
  expect(optimistic.has("S-new")).toBe(true);
});

it("stops keeping it once the server list has it", () => {
  const optimistic = new Map([["S-new", 1000]]);
  const merged = mergeOptimistic(
    [runWithId("S-new"), runWithId("S-old")],
    [runWithId("S-new")],
    optimistic,
    2000
  );
  expect(merged.map((item: RunSummary) => item.run_id)).toEqual([
    "S-new",
    "S-old",
  ]);
  expect(optimistic.size).toBe(0);
});

it("gives up on a run the server never listed", () => {
  const optimistic = new Map([["S-gone", 1000]]);
  const merged = mergeOptimistic(
    [],
    [runWithId("S-gone")],
    optimistic,
    1000 + OPTIMISTIC_KEEP_MS + 1
  );
  expect(merged).toEqual([]);
  expect(optimistic.size).toBe(0);
});

it("keeps a deleted run out when its last summary arrives late", () => {
  const ids = () =>
    store.getState().runs.items.map((item: RunSummary) => item.run_id);
  upsertRun(run({ run_id: "S-del" }));
  expect(ids()).toContain("S-del");

  updateRun(run({ run_id: "S-del", title: "closed" }));
  forgetRuns(["S-del"]);
  updateRun(run({ run_id: "S-del", title: "late" }));

  expect(ids()).not.toContain("S-del");
});
