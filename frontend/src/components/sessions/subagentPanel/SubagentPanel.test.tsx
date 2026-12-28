// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildTimeline, type TimelineToolNode } from "@/utils/TimelineUtils";
import { toolCallEvent, toolProgressEvent } from "@/testing/events";
import { makeRun } from "@/testing/runs";
import SubagentPanel from "./SubagentPanel";

afterEach(cleanup);

const SUMMARY = makeRun({
  run_id: "S-1",
  task: "task",
  kind: "session",
  connection: "claude-pro",
  model: "opus",
  cwd: "/workspace",
  status: "running",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "running",
  elapsed_s: 60,
  now: null,
  subagents: null,
});

function node(): TimelineToolNode {
  const timeline = buildTimeline([
    toolCallEvent(
      1,
      "a1",
      "Agent",
      {
        subagent_type: "explore",
        description: "List src",
        prompt: "List every file under src",
      },
      {
        kind: "think",
        view: {
          type: "subagent",
          label: "explore",
          summary: "description: List src",
          parent_id: null,
        },
      }
    ),
    toolCallEvent(
      2,
      "c1",
      "Bash",
      { command: "ls src" },
      {
        kind: "execute",
        view: {
          type: "command",
          label: "Bash",
          summary: "command: ls src",
          parent_id: "a1",
        },
      }
    ),
    toolProgressEvent(3, "a1", "completed", {
      content: [
        {
          type: "content",
          content: { type: "text", text: "84 files under src" },
        },
      ],
    }),
  ]);
  const found = timeline[0];
  if (found.type !== "tool") {
    throw new Error("expected a tool node");
  }
  return found;
}

describe("SubagentPanel", () => {
  it("shows the description, the prompt, the calls it made and its result", () => {
    render(
      <SubagentPanel
        node={node()}
        summary={SUMMARY}
        runs={[]}
        onOpenRun={vi.fn()}
      />
    );

    expect(screen.getByText("List src")).toBeTruthy();
    expect(screen.getByText("List every file under src")).toBeTruthy();
    expect(screen.getByText("command: ls src")).toBeTruthy();
    expect(screen.getByText(/84 files under src/)).toBeTruthy();
    expect(screen.getByText("Done")).toBeTruthy();
  });
});
