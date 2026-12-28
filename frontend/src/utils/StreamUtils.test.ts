import { describe, expect, it } from "vitest";
import {
  makeEvent,
  textEvent,
  toolCallEvent,
  turnEndEvent,
} from "@/testing/events";
import { hasFinalAssistantText, liveTextReducer } from "./StreamUtils";

describe("liveTextReducer", () => {
  it("accumulates deltas in order", () => {
    let state = liveTextReducer("", { type: "delta", text: "Hel" });
    state = liveTextReducer(state, { type: "delta", text: "lo, " });
    state = liveTextReducer(state, { type: "delta", text: "world" });
    expect(state).toBe("Hello, world");
  });

  it("drops the live text when the final assistant text event arrives", () => {
    let state = liveTextReducer("", { type: "delta", text: "Hello" });
    state = liveTextReducer(state, {
      type: "events",
      events: [textEvent(3, "Hello")],
    });
    expect(state).toBe("");
    expect(hasFinalAssistantText([textEvent(3, "Hello")])).toBe(true);
  });

  it("starts a fresh live block for the next message", () => {
    let state = liveTextReducer("first", {
      type: "events",
      events: [textEvent(3, "first")],
    });
    state = liveTextReducer(state, { type: "delta", text: "second" });
    expect(state).toBe("second");
  });

  it("keeps live text for user text, tools and turn ends", () => {
    const state = liveTextReducer("streaming", {
      type: "events",
      events: [
        textEvent(1, "prompt", "user"),
        toolCallEvent(2, "t1", "Bash"),
        turnEndEvent(3),
        makeEvent(4, null, { type: "init", init: { model: "m" } }),
      ],
    });
    expect(state).toBe("streaming");
  });

  it("ignores empty assistant text chunks", () => {
    expect(hasFinalAssistantText([textEvent(1, "")])).toBe(false);
  });

  it("reset clears everything", () => {
    expect(liveTextReducer("partial", { type: "reset" })).toBe("");
  });
});
