import type {
  ChassisEvent,
  PlanEntry,
  SessionUpdate,
  ToolCallContent,
  ToolCallStatus,
  ToolKind,
  PermissionOption,
  StopReason,
  ToolView,
} from "@/globals/ts/types/DataInterfaces";

/** Small builders for ChassisEvent fixtures: tests say what they mean, not 10 fields each time. */

export function makeEvent(
  seq: number,
  update: SessionUpdate | null,
  extra: Partial<ChassisEvent> = {}
): ChassisEvent {
  return {
    seq,
    ts: null,
    source: "claude",
    parent_tool_call_id: null,
    truncated: false,
    type: "update",
    update,
    permission: null,
    turn: null,
    init: null,
    channel: null,
    tool_view: null,
    ...extra,
  };
}

export type TextRole = "user" | "assistant" | "thinking";

export function textEvent(
  seq: number,
  value: string,
  role: TextRole = "assistant",
  extra: Partial<ChassisEvent> = {}
): ChassisEvent {
  const sessionUpdate =
    role === "user"
      ? "user_message_chunk"
      : role === "thinking"
        ? "agent_thought_chunk"
        : "agent_message_chunk";
  return makeEvent(
    seq,
    { sessionUpdate, content: { type: "text", text: value } } as SessionUpdate,
    extra
  );
}

export interface CallOptions {
  kind?: ToolKind;
  status?: ToolCallStatus;
  content?: ToolCallContent[];
  ts?: string | null;
  parent?: string | null;
  /** The backend's view of the call. */
  view?: ToolView | null;
}

export function toolCallEvent(
  seq: number,
  toolCallId: string,
  name: string | null,
  rawInput: Record<string, unknown> = {},
  {
    kind = "other",
    status = "in_progress",
    content,
    ts = null,
    parent = null,
    view = null,
  }: CallOptions = {}
): ChassisEvent {
  return makeEvent(
    seq,
    {
      sessionUpdate: "tool_call",
      toolCallId,
      title: name ?? "",
      ...(name === null ? {} : { name }),
      kind,
      status,
      rawInput,
      ...(content ? { content } : {}),
    },
    { ts, parent_tool_call_id: parent, tool_view: view }
  );
}

export function toolProgressEvent(
  seq: number,
  toolCallId: string,
  status: ToolCallStatus,
  {
    content,
    ts = null,
    truncated = false,
    title,
    view = null,
  }: {
    content?: ToolCallContent[];
    ts?: string | null;
    truncated?: boolean;
    title?: string;
    view?: ToolView | null;
  } = {}
): ChassisEvent {
  return makeEvent(
    seq,
    {
      sessionUpdate: "tool_call_update",
      toolCallId,
      status,
      ...(content ? { content } : {}),
      ...(title ? { title } : {}),
    },
    { ts, truncated, tool_view: view }
  );
}

export function planEvent(seq: number, entries: PlanEntry[]): ChassisEvent {
  return makeEvent(seq, { sessionUpdate: "plan", entries });
}

export function turnEndEvent(
  seq: number,
  { stopReason = "end_turn" as StopReason, isError = false, text = null } = {}
): ChassisEvent {
  return makeEvent(seq, null, {
    type: "turn_end",
    turn: { stopReason, is_error: isError, text },
  });
}

export const DEFAULT_OPTIONS: PermissionOption[] = [
  { optionId: "allow", name: "Approve", kind: "allow_once" },
  { optionId: "deny", name: "Deny", kind: "reject_once" },
  {
    optionId: "allow_always",
    name: "Always allow for this session",
    kind: "allow_always",
  },
];

export function permissionRequestEvent(
  seq: number,
  approvalId: string,
  toolCall: {
    toolCallId: string;
    name?: string;
    title?: string;
    rawInput?: unknown;
  },
  options: PermissionOption[] = DEFAULT_OPTIONS,
  ts: string | null = null
): ChassisEvent {
  return makeEvent(seq, null, {
    type: "permission_request",
    ts,
    permission: {
      approval_id: approvalId,
      toolCall: { status: "pending", ...toolCall },
      options,
    },
  });
}

export function permissionResolvedEvent(
  seq: number,
  approvalId: string,
  optionId: string | null
): ChassisEvent {
  return makeEvent(seq, null, {
    type: "permission_resolved",
    permission: {
      approval_id: approvalId,
      outcome: optionId
        ? { outcome: "selected", optionId }
        : { outcome: "cancelled" },
    },
  });
}
