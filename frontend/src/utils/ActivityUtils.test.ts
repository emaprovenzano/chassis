import { describe, expect, it } from "vitest";
import {
  textEvent,
  toolCallEvent,
  toolProgressEvent,
  turnEndEvent,
} from "@/testing/events";
import { deriveActivity } from "./ActivityUtils";

describe("deriveActivity", () => {
  it("is hidden while no turn is running and once the log ends with a turn end", () => {
    expect(deriveActivity([], false, false)).toBeNull();
    expect(deriveActivity([turnEndEvent(1)], true, false)).toBeNull();
  });

  it("is hidden when the turn ended and the user answers next", () => {
    expect(
      deriveActivity([textEvent(1, "done")], true, false, true)
    ).toBeNull();
  });

  it("thinks when the turn has no open tool and no pending approval", () => {
    expect(deriveActivity([], true, false)).toEqual({
      kind: "thinking",
      label: "Thinking…",
    });
    expect(
      deriveActivity(
        [
          textEvent(1, "working"),
          toolCallEvent(
            2,
            "t1",
            "Bash",
            { command: "ls" },
            { kind: "execute" }
          ),
          toolProgressEvent(3, "t1", "completed"),
        ],
        true,
        false
      )
    ).toEqual({ kind: "thinking", label: "Thinking…" });
  });

  it("names an agent's call from the chassis view, never from its JSON", () => {
    const activity = deriveActivity(
      [
        toolCallEvent(
          1,
          "t1",
          "subagent",
          {},
          {
            kind: "think",
            view: {
              type: "subagent",
              label: "explore",
              summary: "description: Elenca file src/main",
              parent_id: null,
            },
          }
        ),
      ],
      true,
      false
    );

    expect(activity).toEqual({
      kind: "tool",
      label: "Running explore: description: Elenca file src/main…",
    });
  });

  it("names the running tool with its summary", () => {
    const activity = deriveActivity(
      [
        toolCallEvent(
          1,
          "t1",
          "Bash",
          { command: "uv run pytest -q" },
          { kind: "execute" }
        ),
        toolCallEvent(
          2,
          "t2",
          "Read",
          { file_path: "/a/b.ts" },
          { kind: "read" }
        ),
      ],
      true,
      false
    );
    expect(activity).toEqual({ kind: "tool", label: "Running Read: /a/b.ts…" });
  });

  it("only looks at the current turn", () => {
    const activity = deriveActivity(
      [
        toolCallEvent(
          1,
          "old",
          "Bash",
          { command: "old" },
          { kind: "execute" }
        ),
        turnEndEvent(2),
        toolCallEvent(
          3,
          "new",
          "Grep",
          { pattern: "todo" },
          { kind: "search" }
        ),
      ],
      true,
      false
    );
    expect(activity).toEqual({ kind: "tool", label: "Running Grep: todo…" });
  });

  it("skips a tool call that already has a failed or completed update", () => {
    const activity = deriveActivity(
      [
        toolCallEvent(
          1,
          "done",
          "Bash",
          { command: "ls" },
          { kind: "execute" }
        ),
        toolProgressEvent(2, "done", "completed"),
      ],
      true,
      false
    );
    expect(activity).toEqual({ kind: "thinking", label: "Thinking…" });
  });

  it("gives an approval precedence over a running tool", () => {
    expect(
      deriveActivity(
        [
          toolCallEvent(
            1,
            "t1",
            "Bash",
            { command: "rm" },
            { kind: "execute" }
          ),
        ],
        true,
        true
      )
    ).toEqual({ kind: "approval", label: "Waiting for your approval" });
  });

  it("goes away while the answer text arrives and comes back only with other work", () => {
    const text = [textEvent(1, "The answer starts")];
    expect(deriveActivity(text, true, false)).toBeNull();
    // Claude streams the text before it is an event
    expect(deriveActivity([], true, false, false, true)).toBeNull();

    const tool = toolCallEvent(2, "t1", "Bash", { command: "ls" }, {});
    expect(deriveActivity([...text, tool], true, false)?.kind).toBe("tool");
    expect(
      deriveActivity(
        [...text, tool, toolProgressEvent(3, "t1", "completed")],
        true,
        false
      )?.kind
    ).toBe("thinking");
  });
});
