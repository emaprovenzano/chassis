import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";

/**
 * Live assistant text fed by ``delta`` WebSocket messages.
 *
 * Deltas arrive token by token; the final assistant ``text`` chunk arrives at
 * the end of the message. When that event lands, the live block is cleared so
 * the same text is not rendered twice (timeline + live block).
 */
export type LiveTextAction =
  | { type: "delta"; text: string }
  | { type: "events"; events: ChassisEvent[] }
  | { type: "reset" };

export function hasFinalAssistantText(events: ChassisEvent[]): boolean {
  return events.some(
    (event) =>
      event.update?.sessionUpdate === "agent_message_chunk" &&
      event.update.content.type === "text" &&
      Boolean(event.update.content.text)
  );
}

export function liveTextReducer(
  current: string,
  action: LiveTextAction
): string {
  switch (action.type) {
    case "delta":
      return current + action.text;
    case "events":
      return hasFinalAssistantText(action.events) ? "" : current;
    case "reset":
      return "";
  }
}
