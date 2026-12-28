import { describe, expect, it } from "vitest";
import { makeEvent } from "@/testing/events";
import { formatThought, thoughtSeconds } from "./EventFlowService";

function thought(ts: string | null) {
  return makeEvent(
    1,
    {
      sessionUpdate: "agent_thought_chunk",
      content: { type: "text", text: "" },
    },
    { ts }
  );
}

describe("thought note", () => {
  it("formats seconds and minutes", () => {
    expect(formatThought(null)).toBe("Thought");
    expect(formatThought(7)).toBe("Thought for 7s");
    expect(formatThought(75)).toBe("Thought for 1m 15s");
  });

  it("measures the gap to the next event, ignoring sub-second or unknown gaps", () => {
    const start = thought("2026-10-20T10:00:00Z");
    expect(thoughtSeconds(start, "2026-10-20T10:00:09Z")).toBe(9);
    expect(thoughtSeconds(start, "2026-10-20T10:00:00.400Z")).toBeNull();
    expect(thoughtSeconds(start, null)).toBeNull();
    expect(thoughtSeconds(thought(null), "2026-10-20T10:00:09Z")).toBeNull();
  });
});
