import {
  chunkText,
  contentText,
  diffItems,
  joinAnswerChunk,
  visibleText,
} from "@/utils/AcpContentUtils";
import type {
  ChannelEvent,
  ChassisEvent,
  PlanEntry,
  ToolCall,
  ToolCallContent,
  ToolCallLocation,
  ToolCallProgress,
  ToolCallStatus,
  ToolKind,
  ToolCallUpdate,
  ToolView,
} from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";
import { decisionForOptionId } from "@/services/SessionsApprovalsService";
import { toolCallName } from "@/utils/ChassisToolUtils";
import { isSubagentView } from "@/utils/ToolViewUtils";

export interface TimelineEventNode {
  type: "event";
  event: ChassisEvent;
}

export interface TimelinePlanNode {
  type: "plan";
  seq: number;
  ts: string | null;
  entries: PlanEntry[];
}

/** The merged state of one ACP tool call: the `tool_call` plus every `tool_call_update`. */
export interface ToolCallState {
  toolCallId: string;
  seq: number;
  name: string | null;
  title: string;
  kind: ToolKind | null;
  status: ToolCallStatus;
  /** Call content plus updates, per the merge rule below. */
  content: ToolCallContent[];
  rawInput: Record<string, unknown> | null;
  locations: ToolCallLocation[];
  truncated: boolean;
  startedAt: string | null;
  /** Timestamp of the last update, for the duration shown on the card. */
  updatedAt: string | null;
  /** Chassis's write guard refused it (a notice named this call): it never ran. */
  denied: boolean;
  /** The user answered "deny" to the approval asked for this call: it never ran. */
  declined: boolean;
  /** The agent dropped it after a denial: it arrived already failed, with no output. */
  dropped?: boolean;
  /** The backend's view of the call, whatever agent made it. */
  view: ToolView | null;
}

export interface TimelineToolNode {
  type: "tool";
  seq: number;
  call: ToolCallState;
  children: TimelineNode[];
}

/** A channel draft, message, state change or gate result. */
export interface TimelineChannelNode {
  type: "channel";
  seq: number;
  item: ChannelEvent;
}

export type TimelineNode =
  TimelineEventNode | TimelineToolNode | TimelinePlanNode | TimelineChannelNode;

const SUBAGENT_TOOL_NAMES = new Set(["task", "agent"]);
const SUMMARY_KEYS = [
  "command",
  "CommandLine",
  "cmd",
  "file_path",
  "path",
  "pattern",
  "description",
] as const;
const MAX_SUMMARY_CHARS = 140;

export function isSubagentTool(toolName: string | null): boolean {
  return toolName !== null && SUBAGENT_TOOL_NAMES.has(toolName.toLowerCase());
}

/** One-line preview of a tool input, used in collapsed tool cards and the list ticker. */
export function summarizeToolInput(
  input: Record<string, unknown> | null
): string {
  if (!input) {
    return "";
  }
  for (const key of SUMMARY_KEYS) {
    const value = input[key];
    if (typeof value === "string" && value.trim()) {
      return oneLine(value, MAX_SUMMARY_CHARS);
    }
  }
  // Nothing a person would read: an empty line, never the call's JSON.
  return "";
}

function oneLine(value: string, maxChars: number): string {
  const compact = visibleText(value.replace(/\s+/g, " ").trim());
  return compact.length > maxChars
    ? `${compact.slice(0, maxChars - 1)}…`
    : compact;
}

function groupBySeq(events: ChassisEvent[]): Map<number, ChassisEvent[]> {
  const groups = new Map<number, ChassisEvent[]>();
  for (const event of events) {
    const list = groups.get(event.seq);
    if (list) {
      list.push(event);
    } else {
      groups.set(event.seq, [event]);
    }
  }
  return groups;
}

/**
 * Merge two views of the same log without duplicating events.
 *
 * A single log line yields several events sharing one ``seq``; the incoming
 * side wins per position, which makes a full history fetch and a live
 * WebSocket snapshot overlap safely.
 */
export function mergeEvents(
  base: ChassisEvent[],
  incoming: ChassisEvent[]
): ChassisEvent[] {
  if (incoming.length === 0) {
    return base;
  }
  const groups = groupBySeq(base);
  for (const [seq, list] of groupBySeq(incoming)) {
    const existing = groups.get(seq);
    if (!existing) {
      groups.set(seq, list);
      continue;
    }
    const merged = existing.slice();
    list.forEach((event, index) => {
      if (index < merged.length) {
        merged[index] = event;
      } else {
        merged.push(event);
      }
    });
    groups.set(seq, merged);
  }
  return [...groups.entries()]
    .sort(([left], [right]) => left - right)
    .flatMap(([, list]) => list);
}

/** Put a hidden review's decision on the call it assesses. */
function applyReview(
  view: ToolView,
  cards: Map<string, TimelineToolNode>
): void {
  const target = view.review_target;
  if (!target || !view.review_status) {
    return;
  }
  const card = cards.get(target);
  if (card?.call.view) {
    card.call.view = { ...card.call.view, review: view.review_status };
  }
}

function asInput(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function cardFromCall(event: ChassisEvent, call: ToolCall): ToolCallState {
  const state: ToolCallState = {
    toolCallId: call.toolCallId,
    seq: event.seq,
    name: call.name ?? null,
    title: call.title,
    kind: call.kind ?? null,
    status: call.status ?? "in_progress",
    content: call.content ?? [],
    rawInput: asInput(call.rawInput),
    locations: call.locations ?? [],
    truncated: event.truncated,
    startedAt: event.ts,
    updatedAt: null,
    denied: false,
    declined: false,
    view: event.tool_view,
  };
  // It arrived already failed, with nothing run: the agent dropped it after a denial.
  if (state.status === "failed" && state.content.length === 0) {
    state.dropped = true;
  }
  return state;
}

/**
 * ACP says a ``tool_call_update`` replaces the call's content. Chassis refines that: the diff of
 * an edit lives only in the ``tool_call`` line (Claude sends the result on its own line), so the
 * call's diff items are kept when the update brings no diff of its own.
 */
export function mergeCallContent(
  current: ToolCallContent[],
  update: ToolCallContent[] | null | undefined
): ToolCallContent[] {
  if (!update) {
    return current;
  }
  if (update.some((item) => item.type === "diff")) {
    return update;
  }
  const diffs = diffItems(current);
  return diffs.length > 0 ? [...diffs, ...update] : update;
}

function applyProgress(
  card: ToolCallState,
  event: ChassisEvent,
  update: ToolCallProgress
): void {
  if (update.title !== undefined) {
    card.title = update.title;
  }
  if (update.name != null) {
    card.name = update.name;
  }
  if (update.kind != null) {
    card.kind = update.kind;
  }
  if (update.status != null) {
    card.status = update.status;
  }
  if (update.content != null) {
    card.content = mergeCallContent(card.content, update.content);
  }
  if (update.rawInput !== undefined) {
    card.rawInput = asInput(update.rawInput);
  }
  if (update.locations != null) {
    card.locations = update.locations;
  }
  if (event.tool_view !== null) {
    card.view = event.tool_view;
  }
  if (event.truncated) {
    card.truncated = true;
  }
  card.updatedAt = event.ts;
}

function cardForProgress(
  event: ChassisEvent,
  update: ToolCallUpdate
): ToolCallState {
  return {
    toolCallId: update.toolCallId,
    seq: event.seq,
    name: update.name ?? null,
    title: update.title ?? i18n.t("runs:timeline.toolCall"),
    kind: update.kind ?? null,
    status: update.status ?? "completed",
    content: update.content ?? [],
    rawInput: asInput(update.rawInput),
    locations: update.locations ?? [],
    truncated: event.truncated,
    startedAt: null,
    updatedAt: event.ts,
    denied: false,
    declined: false,
    view: event.tool_view,
  };
}

export interface TimelineOptions {
  /**
   * Join consecutive answer chunks into one message. Left out, each event decides: a streamed
   * event (`source: "acp"`) is joined, a line of an old Claude log is a whole message.
   */
  joinChunks?: boolean;
}

/**
 * Turn a flat event stream into the rendered timeline.
 *
 * - events keep their ``seq`` order,
 * - ``tool_call`` creates a card and ``tool_call_update`` merges into it by ``toolCallId``
 *   (an update without a call still gets a card, so nothing disappears),
 * - events whose ``parent_tool_call_id`` points at a ``Task``/``Agent`` card are nested under it,
 * - ``plan`` updates become their own node; permission and turn-end events are rendered elsewhere.
 */
export function buildTimeline(
  events: ChassisEvent[],
  options: TimelineOptions = {}
): TimelineNode[] {
  const ordered = events
    .map((event, index) => ({ event, index }))
    .sort(
      (left, right) =>
        left.event.seq - right.event.seq || left.index - right.index
    )
    .map((entry) => entry.event);

  const cards = new Map<string, TimelineToolNode>();
  const channelCards = new Map<number, TimelineChannelNode>();
  const roots: TimelineNode[] = [];
  /** approval id -> the tool call it asks about; the ids of calls whose approval the user denied. */
  const askedAbout = new Map<string, string>();
  const declined = new Set<string>();

  for (const event of ordered) {
    if (event.type === "permission_request") {
      const permission = event.permission;
      if (permission?.toolCall?.toolCallId) {
        askedAbout.set(permission.approval_id, permission.toolCall.toolCallId);
      }
      continue;
    }
    if (event.type === "permission_resolved") {
      const permission = event.permission;
      const outcome = permission?.outcome;
      const toolCallId = permission && askedAbout.get(permission.approval_id);
      if (
        toolCallId &&
        outcome?.outcome === "selected" &&
        decisionForOptionId(outcome.optionId) === "deny"
      ) {
        declined.add(toolCallId);
      }
      continue;
    }
    if (event.type === "turn_end" || event.type === "init") {
      continue;
    }
    if (event.type === "channel") {
      const item = event.channel;
      if (!item) {
        continue;
      }
      // A message/draft updates in place by id; a state change and a worker's gate are standalone.
      if (item.kind === "state" || item.message_id == null) {
        containerFor(event, cards, roots).push({
          type: "channel",
          seq: event.seq,
          item,
        });
        continue;
      }
      const existing = channelCards.get(item.message_id);
      if (existing) {
        existing.item = { ...existing.item, ...item };
        continue;
      }
      const node: TimelineChannelNode = {
        type: "channel",
        seq: event.seq,
        item,
      };
      channelCards.set(item.message_id, node);
      containerFor(event, cards, roots).push(node);
      continue;
    }
    const update = event.update;
    if (!update) {
      continue;
    }
    if (update.sessionUpdate === "tool_call") {
      const node: TimelineToolNode = {
        type: "tool",
        seq: event.seq,
        call: cardFromCall(event, update),
        children: [],
      };
      cards.set(update.toolCallId, node);
      // An agent's automatic review is not a row: it is the state of the call it assesses
      // The card stays in the map so its updates merge into it.
      if (event.tool_view?.hidden) {
        applyReview(event.tool_view, cards);
        continue;
      }
      containerFor(event, cards, roots).push(node);
      continue;
    }
    if (update.sessionUpdate === "tool_call_update") {
      const existing = cards.get(update.toolCallId);
      if (event.tool_view?.hidden) {
        applyReview(event.tool_view, cards);
        continue;
      }
      if (existing) {
        applyProgress(existing.call, event, update);
      } else {
        const node: TimelineToolNode = {
          type: "tool",
          seq: event.seq,
          call: cardForProgress(event, update),
          children: [],
        };
        cards.set(update.toolCallId, node);
        containerFor(event, cards, roots).push(node);
      }
      continue;
    }
    if (update.sessionUpdate === "plan") {
      const node: TimelinePlanNode = {
        type: "plan",
        seq: event.seq,
        ts: event.ts,
        entries: update.entries,
      };
      containerFor(event, cards, roots).push(node);
      continue;
    }
    if (update.sessionUpdate === "notice" && update.toolCallId) {
      const denied = cards.get(update.toolCallId);
      if (denied) {
        denied.call.denied = true;
      }
    }
    pushEvent(containerFor(event, cards, roots), event, options.joinChunks);
  }

  for (const toolCallId of declined) {
    const card = cards.get(toolCallId);
    if (card) {
      card.call.declined = true;
    }
  }

  return roots;
}

/**
 * Add an event node. An answer chunk right after another one continues that message: agents
 * stream token-sized pieces, and each piece alone would break the Markdown (`**bold**`, `code`).
 */
function pushEvent(
  container: TimelineNode[],
  event: ChassisEvent,
  joinChunks?: boolean
): void {
  const last = container[container.length - 1];
  const joined =
    (joinChunks ?? isStreamed(event))
      ? joinAnswerChunk(last?.type === "event" ? last.event : null, event)
      : null;
  if (joined) {
    container[container.length - 1] = { type: "event", event: joined };
    return;
  }
  container.push({ type: "event", event });
}

/** Whether the event is one piece of a streamed message (old Claude log lines are whole). */
export function isStreamed(event: ChassisEvent): boolean {
  return event.source === "acp";
}

function containerFor(
  event: ChassisEvent,
  cards: Map<string, TimelineToolNode>,
  roots: TimelineNode[]
): TimelineNode[] {
  // Claude states the parent call in its own metadata, OpenCode in a child session: the backend
  // puts both in the view, so one rule nests either agent's calls.
  const parentId =
    event.parent_tool_call_id ?? event.tool_view?.parent_id ?? null;
  if (parentId) {
    const parent = cards.get(parentId);
    if (
      parent &&
      (isSubagentView(parent.call.view) || isSubagentTool(parent.call.name))
    ) {
      return parent.children;
    }
  }
  return roots;
}

/** Text of the call's result content (the tool output), used by the cards. */
export function callOutputText(call: ToolCallState): string {
  return contentText(call.content);
}

/** Every channel draft still waiting for the user, in thread order (nested calls included). */
export function waitingDrafts(nodes: TimelineNode[]): ChannelEvent[] {
  const out: ChannelEvent[] = [];
  for (const node of nodes) {
    if (node.type === "channel") {
      if (node.item.kind === "draft" && node.item.status === "draft") {
        out.push(node.item);
      }
    } else if (node.type === "tool") {
      out.push(...waitingDrafts(node.children));
    }
  }
  return out;
}

/**
 * One conversation turn over the timeline, as indexes into it: the user message that opens it,
 * the work that folds into a "worked for" row, and what stays visible under the row.
 */
export interface TimelineTurn {
  /** The user message(s) that open the turn. */
  head: number[];
  /** Tools, thoughts, plans and intermediate answers: inside the row. Empty without tools. */
  folded: number[];
  /** Always visible, in order: failed tools that were not retried with success, tools with an approval, channel cards, notices and the last answer. */
  shown: number[];
  /** The last answer of the turn (always in `shown`); null when it has none. */
  answer: number | null;
  /** Top-level tool calls of the turn (also the ones that stay visible). */
  tools: number;
  /** A `turn_end` closed it (or the caller says nothing more is coming). */
  finished: boolean;
  /** First event of the turn to its `turn_end`; while it runs, to its latest event. */
  durationS: number | null;
  /** The model of the latest `init` event before the turn (else the first inside it); null when none was logged. */
  model: string | null;
}

export interface GroupTurnsOptions {
  /** The last turn without a `turn_end` is still running. Off for history pages. */
  live?: boolean;
  /** Tool calls an approval card is attached to: they stay visible with it. */
  approvalToolIds?: ReadonlySet<string>;
  /** Tool calls the session card asked for: they leave the fold, so they can be scrolled to. */
  revealToolIds?: ReadonlySet<string>;
}

function nodeSeq(node: TimelineNode): number {
  return node.type === "event" ? node.event.seq : node.seq;
}

function nodeStart(node: TimelineNode): string | null {
  if (node.type === "event") {
    return node.event.ts;
  }
  if (node.type === "tool") {
    return node.call.startedAt;
  }
  if (node.type === "channel") {
    return node.item.created_at ?? null;
  }
  return node.ts;
}

function nodeEnd(node: TimelineNode): string | null {
  return node.type === "tool"
    ? (node.call.updatedAt ?? node.call.startedAt)
    : nodeStart(node);
}

function updateKind(node: TimelineNode): string | null {
  return node.type === "event"
    ? (node.event.update?.sessionUpdate ?? null)
    : null;
}

function isAnswer(node: TimelineNode): boolean {
  return (
    node.type === "event" &&
    updateKind(node) === "agent_message_chunk" &&
    Boolean(chunkText(node.event.update))
  );
}

function seconds(from: string | null, to: string | null): number | null {
  const start = from ? Date.parse(from) : NaN;
  const end = to ? Date.parse(to) : NaN;
  return Number.isFinite(start) && Number.isFinite(end) && end >= start
    ? Math.round((end - start) / 1000)
    : null;
}

/**
 * Group a timeline into turns (a user message up to its `turn_end`) and say, per turn, what folds
 * into the "worked for" row and what stays visible. Indexes refer to `nodes`, so the caller keeps
 * rendering the nodes with their neighbours.
 */
export function groupTurns(
  nodes: TimelineNode[],
  events: ChassisEvent[],
  { live = false, approvalToolIds, revealToolIds }: GroupTurnsOptions = {}
): TimelineTurn[] {
  const spans: { head: number[]; body: number[] }[] = [];
  nodes.forEach((node, index) => {
    const isUser = updateKind(node) === "user_message_chunk";
    let span = spans[spans.length - 1];
    if (!span || (isUser && span.body.length > 0)) {
      span = { head: [], body: [] };
      spans.push(span);
    }
    (isUser && span.body.length === 0 ? span.head : span.body).push(index);
  });

  const ends = events.filter((event) => event.type === "turn_end");
  const inits = events.filter(
    (event) => event.type === "init" && event.init?.model
  );

  return spans.map((span, at) => {
    const all = [...span.head, ...span.body];
    const firstSeq = nodeSeq(nodes[all[0]]);
    const nextSeq = spans[at + 1]
      ? nodeSeq(nodes[[...spans[at + 1].head, ...spans[at + 1].body][0]])
      : Infinity;
    const end = ends
      .filter((event) => event.seq >= firstSeq && event.seq < nextSeq)
      .at(-1);
    const finished = end !== undefined || !(live && at === spans.length - 1);

    const tools = span.body.filter((i) => nodes[i].type === "tool").length;
    const lastAnswer = span.body.findLast((i) => isAnswer(nodes[i])) ?? -1;
    const pinned = (index: number) => {
      const node = nodes[index];
      if (
        index === lastAnswer ||
        node.type === "channel" ||
        updateKind(node) === "notice"
      ) {
        return true;
      }
      if (node.type !== "tool") {
        return false;
      }
      const call = node.call;
      if (
        approvalToolIds?.has(call.toolCallId) === true ||
        revealToolIds?.has(call.toolCallId) === true
      ) {
        return true;
      }
      if (call.status !== "failed") {
        return false;
      }
      const retried = span.body.some((other) => {
        if (other <= index) {
          return false;
        }
        const later = nodes[other];
        return (
          later.type === "tool" &&
          toolCallName(later.call) === toolCallName(call) &&
          later.call.status === "completed"
        );
      });
      return !retried;
    };
    const folded = tools > 0 ? span.body.filter((i) => !pinned(i)) : [];
    const shown = span.body.filter((i) => !folded.includes(i));

    const start = all.map((i) => nodeStart(nodes[i])).find((ts) => ts) ?? null;
    const last =
      all
        .map((i) => nodeEnd(nodes[i]))
        .filter((ts): ts is string => ts !== null)
        .sort((a, b) => Date.parse(a) - Date.parse(b))
        .at(-1) ?? null;
    const model =
      (
        inits.filter((event) => event.seq <= firstSeq).at(-1) ??
        inits.find((event) => event.seq < nextSeq)
      )?.init?.model ?? null;

    return {
      head: span.head,
      folded,
      shown,
      answer: lastAnswer >= 0 ? lastAnswer : null,
      tools,
      finished,
      durationS: seconds(start, end?.ts ?? last),
      model,
    };
  });
}
