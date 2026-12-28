import { describe, expect, it } from "vitest";
import type { ApprovalInfo } from "@/globals/ts/types/DataInterfaces";
import {
  permissionRequestEvent,
  permissionResolvedEvent,
} from "@/testing/events";
import {
  approvalsReducer,
  decisionForOption,
  type ApprovalAction,
  type ApprovalCardState,
} from "./SessionsApprovalsService";

function approval(
  id: string,
  overrides: Partial<ApprovalInfo> = {}
): ApprovalInfo {
  return {
    approval_id: id,
    tool_name: "Bash",
    input: { command: "rm -rf tmp" },
    tool_use_id: "u1",
    created_at: "2026-10-20T10:00:00Z",
    ...overrides,
  };
}

function reduce(
  state: ApprovalCardState[],
  ...actions: ApprovalAction[]
): ApprovalCardState[] {
  return actions.reduce(approvalsReducer, state);
}

describe("approvalsReducer", () => {
  it("adds snapshot approvals as pending cards", () => {
    const state = reduce([], {
      type: "snapshot",
      approvals: [approval("ap-1")],
    });

    expect(state).toHaveLength(1);
    expect(state[0]).toMatchObject({
      approval_id: "ap-1",
      decision: null,
      toolCall: null,
      options: [],
    });
    expect(state.filter((card) => card.decision === null)).toHaveLength(1);
  });

  it("merges a live approval with the snapshot card without duplicating it", () => {
    const state = reduce(
      [],
      { type: "snapshot", approvals: [approval("ap-1")] },
      {
        type: "approval",
        approval: approval("ap-1", {
          input: { command: "ls" },
          tool_name: "Bash",
        }),
      }
    );

    expect(state).toHaveLength(1);
    expect(state[0].input).toEqual({ command: "ls" });
    expect(state[0].decision).toBeNull();
  });

  it("builds a card from a permission_request event with its ACP call and options", () => {
    const request = permissionRequestEvent(4, "ap-1", {
      toolCallId: "t1",
      name: "Bash",
      title: "Run: ls",
      rawInput: { command: "ls" },
    });

    const state = reduce([], { type: "events", events: [request] });

    expect(state).toHaveLength(1);
    expect(state[0]).toMatchObject({
      approval_id: "ap-1",
      tool_name: "Bash",
      tool_use_id: "t1",
      input: { command: "ls" },
      decision: null,
    });
    expect(state[0].toolCall?.toolCallId).toBe("t1");
    expect(state[0].options.map((option) => option.kind)).toEqual([
      "allow_once",
      "reject_once",
      "allow_always",
    ]);
  });

  it("does not let a snapshot without toolCall/options erase the request payload", () => {
    const request = permissionRequestEvent(4, "ap-1", {
      toolCallId: "t1",
      name: "Bash",
    });

    const state = reduce(
      [],
      { type: "events", events: [request] },
      { type: "snapshot", approvals: [approval("ap-1")] }
    );

    expect(state[0].toolCall?.toolCallId).toBe("t1");
    expect(state[0].options).toHaveLength(3);
  });

  it("keeps the chassis view of the call through a merge", () => {
    const request = permissionRequestEvent(4, "ap-1", {
      toolCallId: "t1",
      name: "call_mcp_tool",
    });
    request.permission = {
      ...request.permission!,
      view: {
        type: "other",
        label: "srv · tool",
        summary: "",
        parent_id: null,
      },
    } as never;

    const state = reduce(
      [],
      { type: "events", events: [request] },
      { type: "snapshot", approvals: [approval("ap-1")] },
      { type: "approval", approval: approval("ap-1") }
    );

    expect(state[0].view?.label).toBe("srv · tool");
  });

  it("resolves a pending card from a permission_resolved event", () => {
    const state = reduce(
      [],
      {
        type: "events",
        events: [permissionRequestEvent(4, "ap-1", { toolCallId: "t1" })],
      },
      {
        type: "events",
        events: [permissionResolvedEvent(5, "ap-1", "allow_always")],
      }
    );

    expect(state).toHaveLength(1);
    expect(state[0].decision).toBe("allow_always");
    expect(state.filter((card) => card.decision === null)).toHaveLength(0);
  });

  it("does not reopen a resolved card when a late approval message arrives", () => {
    const state = reduce(
      [],
      { type: "approval", approval: approval("ap-1") },
      { type: "resolved", approvalId: "ap-1", decision: "deny" },
      { type: "approval", approval: approval("ap-1") }
    );

    expect(state).toHaveLength(1);
    expect(state[0].decision).toBe("deny");
  });

  it("resolves locally after an approval POST", () => {
    const state = reduce(
      [],
      { type: "approval", approval: approval("ap-1") },
      { type: "resolved", approvalId: "ap-1", decision: "allow" }
    );

    expect(state[0].decision).toBe("allow");
  });

  it("marks pending cards missing from a reconnect snapshot as resolved", () => {
    const state = reduce(
      [],
      { type: "approval", approval: approval("ap-1") },
      { type: "snapshot", approvals: [] }
    );

    expect(state[0].decision).toBe("resolved");
    expect(state.filter((card) => card.decision === null)).toHaveLength(0);
  });

  it("keeps a cancelled resolution collapsed as resolved", () => {
    const state = reduce(
      [],
      {
        type: "events",
        events: [permissionRequestEvent(4, "ap-1", { toolCallId: "t1" })],
      },
      { type: "events", events: [permissionResolvedEvent(5, "ap-1", null)] }
    );

    expect(state[0].decision).toBe("resolved");
  });

  it("ignores resolutions for approvals it never saw", () => {
    const state = reduce([], {
      type: "events",
      events: [permissionResolvedEvent(4, "ap-x", "allow")],
    });

    expect(state).toHaveLength(0);
  });
});

describe("decisionForOption", () => {
  it("maps the ACP option kinds onto the chassis decisions", () => {
    expect(
      decisionForOption({ optionId: "a", name: "Approve", kind: "allow_once" })
    ).toBe("allow");
    expect(
      decisionForOption({ optionId: "b", name: "Always", kind: "allow_always" })
    ).toBe("allow_always");
    expect(
      decisionForOption({ optionId: "c", name: "Deny", kind: "reject_once" })
    ).toBe("deny");
    expect(
      decisionForOption({ optionId: "d", name: "Never", kind: "reject_always" })
    ).toBe("deny");
  });
});

describe("approvals after a stop", () => {
  const request = () =>
    permissionRequestEvent(1, "ap-ghost", {
      toolCallId: "u1",
      name: "Bash",
      title: "Bash",
    });

  it("a request only in the replayed log is not pending: the server snapshot decides", () => {
    const state = reduce(
      [],
      { type: "snapshot", approvals: [] },
      { type: "events", events: [request()], replay: true }
    );

    expect(state.filter((card) => card.decision === null)).toEqual([]);
    expect(state[0].decision).toBe("resolved");
  });

  it("a replayed request that the server still has pending stays answerable", () => {
    const state = reduce(
      [],
      { type: "snapshot", approvals: [approval("ap-ghost")] },
      { type: "events", events: [request()], replay: true }
    );

    expect(state.filter((card) => card.decision === null)).toHaveLength(1);
  });

  it("a snapshot after the replayed log revives the card it says is pending", () => {
    const state = reduce(
      [],
      { type: "events", events: [request()], replay: true },
      { type: "snapshot", approvals: [approval("ap-ghost")] }
    );

    expect(state).toHaveLength(1);
    expect(state[0].decision).toBeNull();
    expect(state[0].stale).toBe(false);
  });

  it("a resolved card that is not stale is not reopened by a snapshot or a replay", () => {
    const resolved = reduce(
      [],
      { type: "approval", approval: approval("ap-ghost") },
      { type: "resolved", approvalId: "ap-ghost", decision: "deny" }
    );

    const afterSnapshot = reduce(resolved, {
      type: "snapshot",
      approvals: [approval("ap-ghost")],
    });
    const afterReplay = reduce(resolved, {
      type: "events",
      events: [request()],
      replay: true,
    });

    expect(afterSnapshot[0].decision).toBe("deny");
    expect(afterReplay[0].decision).toBe("deny");
  });

  it("a live request is pending, and the server's own message revives a stale card", () => {
    expect(
      reduce([], { type: "events", events: [request()] }).filter(
        (card) => card.decision === null
      )
    ).toHaveLength(1);

    const state = reduce(
      [],
      { type: "events", events: [request()], replay: true },
      { type: "approval", approval: approval("ap-ghost") }
    );
    expect(state.filter((card) => card.decision === null)).toHaveLength(1);
  });

  it.each([
    ["allow", "allow"],
    ["deny", "deny"],
    ["allow_always", "allow_always"],
  ])(
    "a replayed request with its %s resolution keeps the real decision and cannot be answered",
    (optionId, expected) => {
      const state = reduce(
        [],
        { type: "snapshot", approvals: [] },
        {
          type: "events",
          events: [request(), permissionResolvedEvent(2, "ap-ghost", optionId)],
          replay: true,
        }
      );

      expect(state[0].decision).toBe(expected);
      expect(state[0].stale).toBe(true);
      expect(state.filter((card) => card.decision === null)).toEqual([]);
    }
  );

  it("an expired card is closed and says so", () => {
    const state = reduce(
      [],
      { type: "snapshot", approvals: [approval("ap-1")] },
      {
        type: "expired",
        approvalId: "ap-1",
      }
    );

    expect(state[0].decision).toBe("expired");
  });
});
