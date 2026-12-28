import type {
  ChassisEvent,
  ToolCallStatus,
  ToolView,
} from "@/globals/ts/types/DataInterfaces";
import { summarizeToolInput } from "./TimelineUtils";
import { viewLabel } from "@/utils/ToolViewUtils";
import i18n from "@/libs/lang/i18n";

export type Activity =
  | { kind: "thinking"; label: string }
  | { kind: "tool"; label: string }
  | { kind: "approval"; label: string };

interface OpenCall {
  toolCallId: string;
  name: string | null;
  rawInput: Record<string, unknown> | null;
  view: ToolView | null;
}

/**
 * What the agent is doing right now, for the line at the end of the thread.
 * ``null`` once the turn is over: not running, or the log ends with a ``turn_end``. It is also
 * ``null`` while the answer text is arriving (``streamingText``, or the last thing in the turn is
 * answer text), and comes back only when other work follows, such as a tool.
 */
export function deriveActivity(
  events: ChassisEvent[],
  running: boolean,
  approvalPending: boolean,
  awaitingReply = false,
  streamingText = false
): Activity | null {
  // An external session whose turn ended is "your turn", not thinking.
  if (!running || awaitingReply) {
    return null;
  }
  const ordered = [...events].sort((left, right) => left.seq - right.seq);
  if (ordered.at(-1)?.type === "turn_end") {
    return null;
  }
  if (approvalPending) {
    return {
      kind: "approval",
      label: i18n.t("sessions:activity.waitingForYourApproval"),
    };
  }
  const lastTurnEnd = ordered.findLastIndex(
    (event) => event.type === "turn_end"
  );
  const calls = new Map<string, OpenCall>();
  const statuses = new Map<string, ToolCallStatus>();
  for (const event of ordered.slice(lastTurnEnd + 1)) {
    const update = event.update;
    if (!update) {
      continue;
    }
    if (update.sessionUpdate === "tool_call") {
      calls.set(update.toolCallId, {
        toolCallId: update.toolCallId,
        name: update.name ?? null,
        rawInput:
          update.rawInput !== null && typeof update.rawInput === "object"
            ? (update.rawInput as Record<string, unknown>)
            : null,
        view: event.tool_view,
      });
      statuses.set(update.toolCallId, update.status ?? "in_progress");
    } else if (update.sessionUpdate === "tool_call_update") {
      if (update.status) {
        statuses.set(update.toolCallId, update.status);
      }
      const known = calls.get(update.toolCallId);
      if (known && event.tool_view !== null) {
        known.view = event.tool_view;
      }
    }
  }
  const open = [...calls.values()].reverse().find((call) => {
    const status = statuses.get(call.toolCallId);
    return status !== "completed" && status !== "failed";
  });
  if (open) {
    const name = viewLabel(open.view, open.name);
    const summary = open.view?.summary ?? summarizeToolInput(open.rawInput);
    return {
      kind: "tool",
      label: summary
        ? i18n.t("sessions:activity.running", { name, summary })
        : i18n.t("sessions:activity.running2", { name }),
    };
  }
  const lastUpdate = ordered
    .slice(lastTurnEnd + 1)
    .findLast((event) => event.update !== null && event.update !== undefined);
  if (
    streamingText ||
    lastUpdate?.update?.sessionUpdate === "agent_message_chunk"
  ) {
    return null;
  }
  return { kind: "thinking", label: i18n.t("sessions:activity.thinking") };
}
