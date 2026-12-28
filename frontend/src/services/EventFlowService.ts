import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import { chunkText } from "@/utils/AcpContentUtils";
import i18n from "@/libs/lang/i18n";
import type { TimelineNode } from "@/utils/TimelineUtils";

function isUserText(event: ChassisEvent): boolean {
  return event.update?.sessionUpdate === "user_message_chunk";
}

function isAssistantText(event: ChassisEvent): boolean {
  return event.update?.sessionUpdate === "agent_message_chunk";
}

/**
 * For each node, whether an assistant message starts a new answer: the author
 * header shows once per turn, not after every tool card.
 */
export function assistantHeaderFlags(nodes: TimelineNode[]): boolean[] {
  let inAnswer = false;
  return nodes.map((node) => {
    if (node.type !== "event") {
      return false;
    }
    if (isUserText(node.event)) {
      inAnswer = false;
      return false;
    }
    if (isAssistantText(node.event) && chunkText(node.event.update)) {
      const starts = !inAnswer;
      inAnswer = true;
      return starts;
    }
    return false;
  });
}

export function formatThought(seconds: number | null): string {
  if (seconds === null) {
    return i18n.t("sessions:eventFlow.thought");
  }
  if (seconds < 60) {
    return i18n.t("sessions:eventFlow.thoughtForS", { n: seconds });
  }
  return i18n.t("sessions:eventFlow.thoughtForMS", {
    m: Math.floor(seconds / 60),
    s: seconds % 60,
  });
}

/** Whole seconds between a thinking event and the next one; ``null`` when unknown or under 1s. */
export function thoughtSeconds(
  event: ChassisEvent,
  nextTs: string | null
): number | null {
  const start = event.ts ? Date.parse(event.ts) : NaN;
  const end = nextTs ? Date.parse(nextTs) : NaN;
  if (!Number.isFinite(start) || !Number.isFinite(end)) {
    return null;
  }
  const seconds = Math.round((end - start) / 1000);
  return seconds >= 1 ? seconds : null;
}
