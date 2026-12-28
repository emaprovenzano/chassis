// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  isUnread,
  loadSeen,
  markSeen,
  resetSeenCache,
} from "./RunsUnreadService";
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

beforeEach(() => {
  window.localStorage.clear();
  resetSeenCache();
});

describe("seen seqs", () => {
  it("marks a run seen and never moves backwards", () => {
    markSeen("S-1", 4);
    expect(loadSeen()).toEqual({ "S-1": 4 });
    markSeen("S-1", 2);
    expect(loadSeen()).toEqual({ "S-1": 4 });
    markSeen("S-1", 9);
    expect(loadSeen()).toEqual({ "S-1": 9 });
    expect(
      JSON.parse(window.localStorage.getItem("chassis.lastSeenSeq") ?? "{}")
    ).toEqual({
      "S-1": 9,
    });
  });

  it("treats old local storage as empty", () => {
    window.localStorage.setItem("chassis.lastSeenSeq", "not json");
    resetSeenCache();
    expect(loadSeen()).toEqual({});
  });
});

describe("unread results", () => {
  it("compares a run's last result with what the user saw", () => {
    expect(
      isUnread(run({ run_id: "S-1", last_result_seq: 2 }), { "S-1": 2 })
    ).toBe(false);
    expect(
      isUnread(run({ run_id: "S-1", last_result_seq: 3 }), { "S-1": 2 })
    ).toBe(true);
    expect(isUnread(run({ run_id: "S-1" }), {})).toBe(false);
  });
});
