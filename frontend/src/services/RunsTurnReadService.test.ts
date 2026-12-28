// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  isTurnUnread,
  markTurnRead,
  resetTurnReadCache,
  turnEnded,
  turnStamp,
  unreadCount,
  type TurnRead,
} from "./RunsTurnReadService";
import { makeRun } from "@/testing/runs";

function run(overrides: Partial<RunSummary> = {}): RunSummary {
  return makeRun({
    run_id: "S-1",
    task: "T-1",
    kind: "session",
    connection: "claude-pro",
    model: "sonnet",
    cwd: "/w",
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
    live: true,
    ...overrides,
  });
}

beforeEach(() => {
  window.localStorage.clear();
  resetTurnReadCache();
});

describe("your turn read state", () => {
  it("marks a waiting session unread until that turn is read", () => {
    const waiting = run();
    const read: TurnRead = {};
    expect(isTurnUnread(waiting, read)).toBe(true);
    expect(isTurnUnread(waiting, { "S-1": turnStamp(waiting) ?? "" })).toBe(
      false
    );
  });

  it("is your turn again at the next turn end", () => {
    const waiting = run();
    const read = { "S-1": turnStamp(waiting) ?? "" };
    const nextTurn = run({ last_result_seq: 9 });
    expect(isTurnUnread(waiting, read)).toBe(false);
    expect(isTurnUnread(nextTurn, read)).toBe(true);
  });

  it("is unread again when the last result moves past the read mark", () => {
    const readAtFour = run({ last_result_seq: 4 });
    const read = { "S-1": turnStamp(readAtFour) ?? "" };
    const atNine = run({ last_result_seq: 9 });
    expect(read["S-1"]).toBe("seq:4");
    expect(isTurnUnread(readAtFour, read)).toBe(false);
    expect(isTurnUnread(atNine, read)).toBe(true);
  });

  it("is your turn for an open idle session, and not for one that is working or gone", () => {
    const idle = run({
      awaiting_reply: false,
      status: "idle",
      effective_status: "idle",
      live: true,
    });
    expect(turnEnded(idle)).toBe(true);
    expect(isTurnUnread(idle, {})).toBe(true);

    // A closed session (done, failed, or restored with no engine) is history, not a pending turn.
    const closed = run({
      status: "idle",
      effective_status: "idle",
      live: false,
    });
    expect(turnEnded(closed)).toBe(false);
    expect(isTurnUnread(closed, {})).toBe(false);
    expect(
      isTurnUnread(run({ status: "done", effective_status: "done" }), {})
    ).toBe(false);
    expect(
      isTurnUnread(run({ status: "error", effective_status: "error" }), {})
    ).toBe(false);

    expect(
      isTurnUnread(
        run({
          awaiting_reply: false,
          status: "running",
          effective_status: "running",
        }),
        {}
      )
    ).toBe(false);
    expect(
      isTurnUnread(
        run({
          awaiting_reply: false,
          status: "done",
          effective_status: "done",
        }),
        {}
      )
    ).toBe(false);
    // a worker is never "your turn": only sessions end turns
    expect(
      isTurnUnread(
        run({ kind: "worker", status: "idle", effective_status: "idle" }),
        {}
      )
    ).toBe(false);
  });

  it("keeps the mark with nothing per-turn to key on", () => {
    const restored = run({
      ended_at: null,
      last_result_seq: null,
      status: "idle",
      effective_status: "idle",
    });
    expect(turnStamp(restored)).toBe(restored.started_at);
    expect(isTurnUnread(restored, { "S-1": String(restored.started_at) })).toBe(
      false
    );
  });

  it("uses ended_at as the stamp, then the last result sequence, then the start", () => {
    expect(turnStamp(run({ ended_at: "2026-10-20T11:00:00Z" }))).toBe(
      "2026-10-20T11:00:00Z"
    );
    expect(turnStamp(run({ last_result_seq: 4 }))).toBe("seq:4");
    expect(turnStamp(run({ last_result_seq: null }))).toBe(
      "2026-10-20T10:00:00Z"
    );
  });

  it("keeps the mark in the browser, shared by every window of the origin", () => {
    const waiting = run();
    markTurnRead(waiting);
    expect(
      JSON.parse(window.localStorage.getItem("chassis.turnRead") ?? "{}")
    ).toEqual({
      "S-1": turnStamp(waiting),
    });
    resetTurnReadCache(); // another window reading the same storage
    expect(isTurnUnread(waiting, { "S-1": turnStamp(waiting) ?? "" })).toBe(
      false
    );
  });

  it("counts the unread sessions of a list", () => {
    const read = { "S-1": "seq:7" };
    const runs = [
      run(), // read at this turn
      run({ run_id: "S-2", last_result_seq: 3 }),
      run({ run_id: "S-3", last_result_seq: 1 }),
      run({
        run_id: "S-4",
        last_result_seq: 1,
        awaiting_reply: false,
        status: "done",
        effective_status: "done",
      }),
    ];
    expect(unreadCount(runs, read)).toBe(2);
  });
});
