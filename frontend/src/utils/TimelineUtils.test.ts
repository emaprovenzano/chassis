import { describe, expect, it } from "vitest";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import { chunkText, diffItems } from "@/utils/AcpContentUtils";
import {
  textEvent,
  toolCallEvent,
  toolProgressEvent,
  planEvent,
  turnEndEvent,
  permissionRequestEvent,
  makeEvent,
} from "@/testing/events";
import {
  buildTimeline,
  callOutputText,
  groupTurns,
  mergeEvents,
  summarizeToolInput,
  waitingDrafts,
  type TimelineToolNode,
} from "./TimelineUtils";

function asTool(node: unknown): TimelineToolNode {
  if (
    node === null ||
    typeof node !== "object" ||
    (node as TimelineToolNode).type !== "tool"
  ) {
    throw new Error("expected a tool node");
  }
  return node as TimelineToolNode;
}

const diff = (path: string, oldText: string | null, newText: string) =>
  ({ type: "diff", path, oldText, newText }) as const;

describe("buildTimeline", () => {
  it("joins consecutive answer chunks into one message (ACP streams token-sized pieces)", () => {
    const timeline = buildTimeline(
      [
        textEvent(0, "Done: **Go-"),
        textEvent(1, "live** is `ch-"),
        textEvent(2, "4025` now"),
        toolCallEvent(3, "u1", "Bash", { command: "ls" }),
        textEvent(4, "after the tool"),
      ],
      { joinChunks: true }
    );

    expect(timeline).toHaveLength(3);
    const first = timeline[0];
    expect(first.type === "event" && chunkText(first.event.update)).toBe(
      "Done: **Go-live** is `ch-4025` now"
    );
    // the pieces after a tool card start a new message
    const last = timeline[2];
    expect(last.type === "event" && chunkText(last.event.update)).toBe(
      "after the tool"
    );
  });

  it("drops an agent's automatic review and puts its decision on the call", () => {
    const timeline = buildTimeline([
      toolCallEvent(
        0,
        "mcp1",
        "mcp.chassis.mem_read",
        { server: "chassis", tool: "mem_read" },
        {
          view: {
            type: "other",
            label: "chassis · mem_read",
            summary: "path: context/conventions.md",
            parent_id: null,
          },
        }
      ),
      toolCallEvent(
        1,
        "guardian1",
        "Guardian Review",
        {},
        {
          view: {
            type: "other",
            label: "",
            summary: "",
            parent_id: null,
            hidden: true,
            review_target: "mcp1",
            review_status: "approved",
          },
        }
      ),
    ]);

    expect(timeline).toHaveLength(1);
    const call = asTool(timeline[0]).call;
    expect(call.view?.label).toBe("chassis · mem_read");
    expect(call.view?.review).toBe("approved");
  });

  it("does not glue a user message or a thought to the answer", () => {
    const timeline = buildTimeline(
      [
        textEvent(0, "q", "user"),
        textEvent(1, "think", "thinking"),
        textEvent(2, "a"),
        textEvent(3, "b"),
      ],
      { joinChunks: true }
    );

    expect(timeline).toHaveLength(3);
  });

  it("leaves whole messages alone unless the events come from an ACP agent", () => {
    const timeline = buildTimeline([textEvent(0, "one"), textEvent(1, "two")]);

    expect(timeline).toHaveLength(2);
  });

  it("nests a subagent's calls from the backend view, for Claude and OpenCode alike", () => {
    const timeline = buildTimeline([
      toolCallEvent(
        0,
        "agent-1",
        "Agent",
        { description: "explore" },
        {
          kind: "think",
          view: {
            type: "subagent",
            label: "explore",
            summary: "description: explore",
            parent_id: null,
          },
        }
      ),
      toolCallEvent(
        1,
        "bash-1",
        "Bash",
        { command: "ls" },
        {
          kind: "execute",
          view: {
            type: "command",
            label: "Bash",
            summary: "command: ls",
            parent_id: "agent-1",
          },
        }
      ),
    ]);

    expect(timeline).toHaveLength(1);
    const task = asTool(timeline[0]);
    expect(task.call.view?.type).toBe("subagent");
    expect(task.children.map((child) => child.type)).toEqual(["tool"]);
  });

  it("merges a tool_call with its tool_call_update by toolCallId", () => {
    const timeline = buildTimeline([
      textEvent(0, "running a command"),
      toolCallEvent(1, "u1", "Bash", { command: "ls" }, { kind: "execute" }),
      toolProgressEvent(2, "u1", "completed", {
        content: [{ type: "content", content: { type: "text", text: "a.ts" } }],
      }),
    ]);

    expect(timeline).toHaveLength(2);
    expect(timeline[0].type).toBe("event");
    const tool = asTool(timeline[1]);
    expect(tool.call.name).toBe("Bash");
    expect(tool.call.kind).toBe("execute");
    expect(tool.call.status).toBe("completed");
    expect(callOutputText(tool.call)).toBe("a.ts");
    expect(tool.children).toHaveLength(0);
  });

  it("keeps the call diff when the update brings no diff of its own", () => {
    const timeline = buildTimeline([
      toolCallEvent(
        0,
        "e1",
        "Edit",
        { file_path: "/w/x.py" },
        {
          kind: "edit",
          content: [diff("/w/x.py", "old", "new")],
        }
      ),
      toolProgressEvent(1, "e1", "completed", {
        content: [
          {
            type: "content",
            content: { type: "text", text: "The file has been updated." },
          },
        ],
      }),
    ]);

    const tool = asTool(timeline[0]);
    expect(diffItems(tool.call.content)).toEqual([
      diff("/w/x.py", "old", "new"),
    ]);
    expect(callOutputText(tool.call)).toBe("The file has been updated.");
  });

  it("lets an update with its own diff replace the call content", () => {
    const timeline = buildTimeline([
      toolCallEvent(
        0,
        "e1",
        "Edit",
        {},
        {
          kind: "edit",
          content: [diff("/w/x.py", "a", "b")],
        }
      ),
      toolProgressEvent(1, "e1", "completed", {
        content: [diff("/w/x.py", "a", "c")],
      }),
    ]);

    const tool = asTool(timeline[0]);
    expect(diffItems(tool.call.content)).toEqual([diff("/w/x.py", "a", "c")]);
  });

  it("keeps the update content when the call had none", () => {
    const timeline = buildTimeline([
      toolCallEvent(0, "r1", "Read", { file_path: "/a.md" }, { kind: "read" }),
      toolProgressEvent(1, "r1", "completed", {
        content: [
          { type: "content", content: { type: "text", text: "# Title" } },
        ],
      }),
    ]);

    const tool = asTool(timeline[0]);
    expect(diffItems(tool.call.content)).toEqual([]);
    expect(callOutputText(tool.call)).toBe("# Title");
  });

  it("gives an update without a call its own card, so nothing disappears", () => {
    const timeline = buildTimeline([
      toolProgressEvent(0, "lost", "failed", {
        content: [{ type: "content", content: { type: "text", text: "boom" } }],
      }),
    ]);

    const tool = asTool(timeline[0]);
    expect(tool.call.toolCallId).toBe("lost");
    expect(tool.call.status).toBe("failed");
    expect(callOutputText(tool.call)).toBe("boom");
  });

  it("nests subagent events under the Task card", () => {
    const timeline = buildTimeline([
      toolCallEvent(0, "task-1", "Task", { description: "explore" }),
      textEvent(1, "child text", "assistant", {
        parent_tool_call_id: "task-1",
      }),
      toolCallEvent(
        2,
        "u2",
        "Read",
        { file_path: "/x" },
        {
          kind: "read",
          parent: "task-1",
        }
      ),
      toolProgressEvent(4, "task-1", "completed", {
        content: [
          { type: "content", content: { type: "text", text: "report" } },
        ],
      }),
    ]);

    expect(timeline).toHaveLength(1);
    const task = asTool(timeline[0]);
    expect(task.call.name).toBe("Task");
    expect(task.call.status).toBe("completed");
    expect(callOutputText(task.call)).toBe("report");
    expect(task.children).toHaveLength(2);
    expect(task.children[0]).toMatchObject({
      type: "event",
      event: { seq: 1 },
    });
    const read = asTool(task.children[1]);
    expect(read.call.name).toBe("Read");
  });

  it("does not nest under a non-subagent tool card", () => {
    const timeline = buildTimeline([
      toolCallEvent(0, "b1", "Bash", { command: "ls" }, { kind: "execute" }),
      textEvent(1, "stray", "assistant", { parent_tool_call_id: "b1" }),
    ]);

    expect(timeline).toHaveLength(2);
    expect(asTool(timeline[0]).children).toHaveLength(0);
  });

  it("keeps nodes ordered by seq regardless of input order", () => {
    const timeline = buildTimeline([
      turnEndEvent(3),
      toolCallEvent(1, "u1", "Bash", {}, { kind: "execute" }),
      textEvent(0, "first"),
      toolProgressEvent(2, "u1", "completed"),
    ]);

    expect(timeline.map((node) => node.type)).toEqual(["event", "tool"]);
    expect(timeline[0].type === "event" && timeline[0].event.seq).toBe(0);
    expect(asTool(timeline[1]).call.seq).toBe(1);
  });

  it("renders a plan update as its own node and hides permissions and turn ends", () => {
    const timeline = buildTimeline([
      planEvent(0, [
        { content: "Read", priority: "medium", status: "pending" },
      ]),
      permissionRequestEvent(1, "ap-1", { toolCallId: "t1", name: "Bash" }),
      turnEndEvent(2),
    ]);

    expect(timeline).toHaveLength(1);
    expect(timeline[0]).toMatchObject({
      type: "plan",
      entries: [{ content: "Read", priority: "medium", status: "pending" }],
    });
  });
});

describe("mergeEvents", () => {
  it("appends new events without duplicating the overlap", () => {
    const merged = mergeEvents(
      [textEvent(0, "first"), textEvent(1, "second")],
      [textEvent(1, "second"), textEvent(2, "third")]
    );

    expect(merged.map((item) => item.seq)).toEqual([0, 1, 2]);
    expect(merged.map((item) => item.update?.sessionUpdate)).toEqual([
      "agent_message_chunk",
      "agent_message_chunk",
      "agent_message_chunk",
    ]);
  });

  it("keeps multiple events that share a seq line", () => {
    const line = [textEvent(0, "a"), toolCallEvent(0, "u1", "Bash")];
    const merged = mergeEvents(line, [...line, textEvent(1, "c")]);

    expect(merged).toHaveLength(3);
    expect(merged.map((item) => item.update?.sessionUpdate)).toEqual([
      "agent_message_chunk",
      "tool_call",
      "agent_message_chunk",
    ]);
  });
});

describe("summarizeToolInput", () => {
  it("prefers command, file_path, pattern and description in that order", () => {
    expect(summarizeToolInput({ command: "ls", file_path: "/a.ts" })).toBe(
      "ls"
    );
    expect(summarizeToolInput({ file_path: "/a.ts", pattern: "TODO" })).toBe(
      "/a.ts"
    );
    expect(
      summarizeToolInput({ pattern: "TODO", description: "find it" })
    ).toBe("TODO");
    expect(summarizeToolInput({ description: "find it" })).toBe("find it");
  });

  it("shows nothing when no field is worth reading, never the call's JSON", () => {
    expect(summarizeToolInput({ other: "a   b" })).toBe("");
  });
});

function channelEvent(
  seq: number,
  channel: Record<string, unknown>
): import("@/globals/ts/types/DataInterfaces").ChassisEvent {
  return {
    seq,
    ts: null,
    source: "acp",
    parent_tool_call_id: null,
    truncated: false,
    type: "channel",
    update: null,
    permission: null,
    turn: null,
    init: null,
    channel: channel as never,
    tool_view: null,
  };
}

describe("buildTimeline channel events", () => {
  it("merges a draft and its later statuses by message id", () => {
    const timeline = buildTimeline([
      channelEvent(0, {
        kind: "draft",
        draft_id: "cd-1",
        message_id: 4,
        from: "S-1",
        text: "hello",
        status: "draft",
      }),
      channelEvent(1, {
        kind: "message",
        channel_id: "ch-1",
        message_id: 4,
        from: "S-1",
        to: "S-2",
        text: "hello",
        status: "pending",
      }),
      channelEvent(2, {
        kind: "message",
        channel_id: "ch-1",
        message_id: 4,
        from: "S-1",
        to: "S-2",
        text: "hello",
        status: "delivered",
      }),
    ]);
    expect(timeline).toHaveLength(1);
    expect(timeline[0].type).toBe("channel");
    if (timeline[0].type === "channel") {
      expect(timeline[0].item.kind).toBe("message");
      expect(timeline[0].item.status).toBe("delivered");
      expect(timeline[0].item.channel_id).toBe("ch-1");
    }
  });

  it("keeps state changes and a worker gate standalone", () => {
    const timeline = buildTimeline([
      channelEvent(0, {
        kind: "state",
        channel_id: "ch-1",
        status: "paused",
        reason: "loop guard",
      }),
      channelEvent(1, {
        kind: "gate",
        message_id: null,
        gate: {
          ok: false,
          number: 1,
          summary: "",
          commands: [],
          duration_ms: 1,
        },
      }),
    ]);
    expect(timeline).toHaveLength(2);
    expect(timeline.every((node) => node.type === "channel")).toBe(true);
  });
});

function makeInit(seq: number, model: string) {
  return {
    ...textEvent(seq, ""),
    type: "init",
    update: null,
    init: { model },
  } as ChassisEvent;
}

describe("groupTurns", () => {
  const at = (s: number) => `2026-11-17T10:00:${String(s).padStart(2, "0")}Z`;
  const bash = (seq: number, id: string, ts: string) =>
    toolCallEvent(seq, id, "Bash", { command: "ls" }, { kind: "execute", ts });

  it("folds the work of a finished turn and keeps the last answer", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      textEvent(1, "let me look", "assistant", { ts: at(1) }),
      bash(2, "a", at(2)),
      toolProgressEvent(3, "a", "completed", { ts: at(5) }),
      textEvent(4, "done", "assistant", { ts: at(6) }),
      turnEndEvent(5),
    ];
    events[5].ts = at(14);
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.head).toEqual([0]);
    expect(turn.folded).toEqual([1, 2]);
    expect(turn.shown).toEqual([3]);
    expect(turn.tools).toBe(1);
    expect(turn.finished).toBe(true);
    expect(turn.durationS).toBe(14);
  });

  it("takes a tool the session card asked for out of its folded turn", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      bash(1, "a", at(1)),
      textEvent(2, "done", "assistant", { ts: at(2) }),
      turnEndEvent(3),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });

    expect(groupTurns(nodes, events)[0].folded).toEqual([1]);
    const [revealed] = groupTurns(nodes, events, {
      revealToolIds: new Set(["a"]),
    });
    expect(revealed.folded).toEqual([]);
    expect(revealed.shown).toEqual([1, 2]);
  });

  it("splits turns at each user message", () => {
    const events = [
      textEvent(0, "one", "user"),
      textEvent(1, "a1"),
      turnEndEvent(2),
      textEvent(3, "two", "user"),
      textEvent(4, "a2"),
      turnEndEvent(5),
    ];
    const turns = groupTurns(
      buildTimeline(events, { joinChunks: false }),
      events
    );

    expect(turns.map((turn) => turn.head)).toEqual([[0], [2]]);
    expect(turns.every((turn) => turn.finished)).toBe(true);
  });

  it("has no folded work without tools: the whole turn stays visible", () => {
    const events = [
      textEvent(0, "hi", "user"),
      textEvent(1, "thinking", "thinking"),
      textEvent(2, "answer"),
      turnEndEvent(3),
    ];
    const [turn] = groupTurns(
      buildTimeline(events, { joinChunks: false }),
      events
    );

    expect(turn.tools).toBe(0);
    expect(turn.folded).toEqual([]);
    expect(turn.shown).toEqual([1, 2]);
  });

  it("keeps a failed tool visible outside the fold", () => {
    const events = [
      textEvent(0, "go", "user"),
      bash(1, "ok", at(1)),
      bash(2, "bad", at(2)),
      toolProgressEvent(3, "bad", "failed", { ts: at(3) }),
      textEvent(4, "it failed"),
      turnEndEvent(5),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.tools).toBe(2);
    expect(turn.folded).toEqual([1]);
    expect(turn.shown).toEqual([2, 3]);
  });

  it("keeps a tool with an approval visible", () => {
    const events = [
      textEvent(0, "go", "user"),
      bash(1, "a", at(1)),
      bash(2, "b", at(2)),
      textEvent(3, "end"),
      turnEndEvent(4),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events, {
      approvalToolIds: new Set(["b"]),
    });

    expect(turn.folded).toEqual([1]);
    expect(turn.shown).toEqual([2, 3]);
  });

  it("folds a failed tool retried with success under the same name", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      toolCallEvent(
        1,
        "bad",
        "mcp__chassis__todo_add",
        { text: "x" },
        { kind: "other", ts: at(1) }
      ),
      toolProgressEvent(2, "bad", "failed", { ts: at(2) }),
      toolCallEvent(
        3,
        "ok",
        "mcp__chassis__todo_add",
        { text: "x" },
        { kind: "other", ts: at(3) }
      ),
      toolProgressEvent(4, "ok", "completed", { ts: at(4) }),
      turnEndEvent(5),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.folded).toEqual([1, 2]);
    expect(turn.shown).toEqual([]);
  });

  it("keeps a failed tool visible when no later tool with the same name succeeded", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      toolCallEvent(
        1,
        "bad",
        "mcp__chassis__todo_add",
        { text: "x" },
        { kind: "other", ts: at(1) }
      ),
      toolProgressEvent(2, "bad", "failed", { ts: at(2) }),
      turnEndEvent(3),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.folded).toEqual([]);
    expect(turn.shown).toEqual([1]);
  });

  it("keeps a failed tool visible when the later success has another name", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      toolCallEvent(
        1,
        "bad",
        "mcp__chassis__todo_add",
        { text: "x" },
        { kind: "other", ts: at(1) }
      ),
      toolProgressEvent(2, "bad", "failed", { ts: at(2) }),
      toolCallEvent(
        3,
        "ok",
        "mcp__chassis__mem_append",
        { line: "y" },
        { kind: "other", ts: at(3) }
      ),
      toolProgressEvent(4, "ok", "completed", { ts: at(4) }),
      turnEndEvent(5),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.folded).toEqual([2]);
    expect(turn.shown).toEqual([1]);
  });

  it("folds a failed Antigravity MCP call retried with the same tool", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      toolCallEvent(
        1,
        "bad",
        "call_mcp_tool",
        { ServerName: "chassis", ToolName: "mem_append", Arguments: {} },
        { kind: "other", ts: at(1) }
      ),
      toolProgressEvent(2, "bad", "failed", { ts: at(2) }),
      toolCallEvent(
        3,
        "ok",
        "call_mcp_tool",
        { ServerName: "chassis", ToolName: "mem_append", Arguments: {} },
        { kind: "other", ts: at(3) }
      ),
      toolProgressEvent(4, "ok", "completed", { ts: at(4) }),
      turnEndEvent(5),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.folded).toEqual([1, 2]);
    expect(turn.shown).toEqual([]);
  });

  it("keeps a failed Antigravity MCP call pinned when another tool succeeds", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      toolCallEvent(
        1,
        "bad",
        "call_mcp_tool",
        { ServerName: "chassis", ToolName: "mem_append", Arguments: {} },
        { kind: "other", ts: at(1) }
      ),
      toolProgressEvent(2, "bad", "failed", { ts: at(2) }),
      toolCallEvent(
        3,
        "ok",
        "call_mcp_tool",
        { ServerName: "chassis", ToolName: "todo_add", Arguments: {} },
        { kind: "other", ts: at(3) }
      ),
      toolProgressEvent(4, "ok", "completed", { ts: at(4) }),
      turnEndEvent(5),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });
    const [turn] = groupTurns(nodes, events);

    expect(turn.folded).toEqual([2]);
    expect(turn.shown).toEqual([1]);
  });

  it("treats the last turn without turn_end as running only when live", () => {
    const events = [
      textEvent(0, "go", "user", { ts: at(0) }),
      bash(1, "a", at(1)),
      toolProgressEvent(2, "a", "completed", { ts: at(48) }),
    ];
    const nodes = buildTimeline(events, { joinChunks: false });

    const [running] = groupTurns(nodes, events, { live: true });
    expect(running.finished).toBe(false);
    expect(running.durationS).toBe(48);
    expect(running.folded).toEqual([1]);

    const [page] = groupTurns(nodes, events);
    expect(page.finished).toBe(true);
  });

  it("takes the model of the latest init event", () => {
    const events = [
      { ...makeInit(0, "sonnet") },
      textEvent(1, "a", "user"),
      textEvent(2, "b"),
      turnEndEvent(3),
      { ...makeInit(4, "opus") },
      textEvent(5, "c", "user"),
      textEvent(6, "d"),
    ];
    const turns = groupTurns(
      buildTimeline(events, { joinChunks: false }),
      events
    );

    expect(turns.map((turn) => turn.model)).toEqual(["sonnet", "opus"]);
  });

  it("reads the init event the backend logs ahead of every turn of a session, so a switch shows where it happens", () => {
    const events = [
      makeInit(0, "sonnet"),
      textEvent(1, "a", "user"),
      textEvent(2, "b"),
      turnEndEvent(3),
      makeInit(4, "sonnet"),
      textEvent(5, "c", "user"),
      textEvent(6, "d"),
      turnEndEvent(7),
      makeInit(8, "opus"),
      textEvent(9, "e", "user"),
      textEvent(10, "f"),
      turnEndEvent(11),
    ];
    const turns = groupTurns(
      buildTimeline(events, { joinChunks: false }),
      events
    );

    expect(turns.map((turn) => turn.model)).toEqual([
      "sonnet",
      "sonnet",
      "opus",
    ]);
  });
});

describe("a call the agent dropped", () => {
  it("marks a call created already failed, with no content", () => {
    const node = asTool(
      buildTimeline([
        toolCallEvent(
          1,
          "t1",
          "Bash",
          { CommandLine: "ls" },
          { kind: "execute", status: "failed" }
        ),
      ])[0]
    );

    expect(node.call.dropped).toBe(true);
  });

  it("keeps a call that ran and then failed as it is", () => {
    const node = asTool(
      buildTimeline([
        toolCallEvent(
          1,
          "t1",
          "Bash",
          { command: "false" },
          { kind: "execute" }
        ),
        toolProgressEvent(2, "t1", "failed"),
      ])[0]
    );

    expect(node.call.dropped).toBeFalsy();
  });
});

describe("waitingDrafts", () => {
  const draft = (seq: number, status = "draft", parent: string | null = null) =>
    makeEvent(seq, null, {
      type: "channel",
      parent_tool_call_id: parent,
      channel: {
        kind: "draft",
        draft_id: `cd-${seq}`,
        message_id: seq,
        from: "S-1",
        text: "please review",
        status,
      },
    });

  it("returns no draft when there is none", () => {
    expect(waitingDrafts(buildTimeline([textEvent(1, "hello")]))).toEqual([]);
  });

  it("returns one and then two waiting drafts in thread order", () => {
    expect(
      waitingDrafts(buildTimeline([draft(1)])).map((item) => item.draft_id)
    ).toEqual(["cd-1"]);
    expect(
      waitingDrafts(buildTimeline([draft(1), draft(2)])).map(
        (item) => item.draft_id
      )
    ).toEqual(["cd-1", "cd-2"]);
  });

  it("walks the nested calls of a subagent", () => {
    const timeline = buildTimeline([
      toolCallEvent(1, "t1", "task", {}, { kind: "other" }),
      draft(2, "draft", "t1"),
    ]);

    expect(waitingDrafts(timeline).map((item) => item.draft_id)).toEqual([
      "cd-2",
    ]);
  });

  it("leaves out a sent and a dropped draft", () => {
    expect(waitingDrafts(buildTimeline([draft(1, "pending")]))).toEqual([]);
    expect(waitingDrafts(buildTimeline([draft(1, "dropped")]))).toEqual([]);
  });
});
