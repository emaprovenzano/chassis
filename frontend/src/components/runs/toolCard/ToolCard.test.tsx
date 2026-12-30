// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  makeEvent,
  permissionRequestEvent,
  permissionResolvedEvent,
  toolCallEvent,
  toolProgressEvent,
} from "@/testing/events";
import { makeRun } from "@/testing/runs";
import { buildTimeline, type TimelineToolNode } from "@/utils/TimelineUtils";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import { RevealToolProvider } from "@/contexts/RevealToolContext";
import ToolCard from "./ToolCard";

afterEach(() => {
  cleanup();
});

const SUMMARY = makeRun({ run_id: "S-1", kind: "session" });

function renderTool(events: ChassisEvent[]) {
  const node = buildTimeline(events)[0] as TimelineToolNode;
  return render(
    <ToolCard node={node} summary={SUMMARY} runs={[]} onOpenRun={() => {}} />
  );
}

const output = (text: string) => ({
  content: [
    { type: "content" as const, content: { type: "text" as const, text } },
  ],
});

describe("ToolCard row", () => {
  it("shows a finished command once, in the row, and closed", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "Bash",
        { command: "pytest -q" },
        { kind: "execute" }
      ),
      toolProgressEvent(2, "t1", "completed", output("3 passed")),
    ]);

    expect(screen.getAllByText("pytest -q")).toHaveLength(1);
    expect(screen.queryByText("3 passed")).toBeNull();
    expect(container.querySelector(".tcard--row")).not.toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("3 passed")).toBeTruthy();
    // opening the detail does not repeat the command
    expect(screen.getAllByText("pytest -q")).toHaveLength(1);
  });

  it("shows the output of a running command, then closes when it ends", () => {
    const running = [
      toolCallEvent(1, "t1", "Bash", { command: "make" }, { kind: "execute" }),
      toolProgressEvent(2, "t1", "in_progress", output("building")),
    ];
    const { unmount } = renderTool(running);
    expect(screen.getByText("building")).toBeTruthy();
    unmount();

    renderTool([...running, toolProgressEvent(3, "t1", "completed")]);
    expect(screen.queryByText("building")).toBeNull();
  });

  it("keeps an edit closed and hints its +added −removed", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "Edit",
        { file_path: "src/a.ts" },
        {
          kind: "edit",
          status: "completed",
          content: [
            {
              type: "diff",
              path: "src/a.ts",
              oldText: "a\n",
              newText: "a\nb\nc\n",
            },
          ],
        }
      ),
    ]);

    expect(screen.getByText("src/a.ts")).toBeTruthy();
    expect(container.querySelector(".stat")?.textContent).toBe("+2 −0");
    expect(screen.getByRole("button").getAttribute("aria-expanded")).toBe(
      "false"
    );
  });

  it("marks a failed call", () => {
    const { container } = renderTool([
      toolCallEvent(1, "t1", "Bash", { command: "false" }, { kind: "execute" }),
      toolProgressEvent(2, "t1", "failed"),
    ]);

    expect(container.querySelector('[data-result="fail"]')).not.toBeNull();
    expect(screen.getByText("exit 1")).toBeTruthy();
  });
});

describe("ToolCard denied by the guard", () => {
  const edit = {
    kind: "edit" as const,
    content: [
      {
        type: "diff" as const,
        path: "CLAUDE.md",
        oldText: "a",
        newText: "a\nb\nc",
      },
    ],
  };
  const notice = makeEvent(3, {
    sessionUpdate: "notice",
    severity: "warning",
    title: "write denied",
    code: "outside_roots",
    toolCallId: "t1",
  });

  it("says Blocked instead of +a -d, in red", () => {
    const { container } = renderTool([
      toolCallEvent(1, "t1", "Edit", { file_path: "CLAUDE.md" }, edit),
      toolProgressEvent(2, "t1", "failed"),
      notice,
    ]);

    expect(screen.getByText("Blocked")).toBeTruthy();
    expect(container.querySelector(".stat")).toBeNull();
    expect(
      container.querySelector('.tcard--row[data-result="fail"]')
    ).not.toBeNull();
  });

  it("shows Failed and the tool error, not the proposed diff, for an edit that ran and failed", () => {
    const { container } = renderTool([
      toolCallEvent(1, "t1", "Edit", { file_path: "CLAUDE.md" }, edit),
      toolProgressEvent(
        2,
        "t1",
        "failed",
        output("<tool_use_error>String to replace not found</tool_use_error>")
      ),
    ]);

    expect(screen.queryByText("Blocked")).toBeNull();
    expect(screen.getByText("Failed")).toBeTruthy();
    expect(container.querySelector(".stat")).toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText(/String to replace not found/)).toBeTruthy();
    expect(container.querySelector(".diff, [class*='diff']")).toBeNull();
  });
});

describe("ToolCard command output fence", () => {
  it("strips the Markdown fence around a command output", () => {
    const { container } = renderTool([
      toolCallEvent(1, "t1", "Bash", { command: "ls" }, { kind: "execute" }),
      toolProgressEvent(2, "t1", "completed", output("```\nfile.txt\n```")),
    ]);

    fireEvent.click(screen.getByRole("button"));
    expect(container.textContent).toContain("file.txt");
    expect(container.textContent).not.toContain("```");
  });
});

describe("ToolCard denied by the user", () => {
  const edit = {
    kind: "edit" as const,
    content: [
      {
        type: "diff" as const,
        path: "a.ts",
        oldText: "a",
        newText: "a\nb\nc",
      },
    ],
  };
  const events = (optionId: string) => [
    toolCallEvent(1, "t1", "Edit", { file_path: "a.ts" }, edit),
    permissionRequestEvent(2, "ap-1", { toolCallId: "t1" }),
    permissionResolvedEvent(3, "ap-1", optionId),
    toolProgressEvent(4, "t1", optionId === "allow" ? "completed" : "failed"),
  ];

  it("says Declined instead of +a -d", () => {
    const { container } = renderTool(events("deny"));

    expect(screen.getByText("Declined")).toBeTruthy();
    expect(container.querySelector(".stat")).toBeNull();
    expect(
      container.querySelector('.tcard--row[data-result="fail"]')
    ).not.toBeNull();
  });

  it("keeps the stats of an edit the user allowed", () => {
    const { container } = renderTool(events("allow"));

    expect(screen.queryByText("Declined")).toBeNull();
    expect(container.querySelector(".stat")).not.toBeNull();
  });
});

describe("ToolCard of any agent", () => {
  const subagentView = {
    type: "subagent" as const,
    label: "spawnAgent",
    summary: "prompt: List the files under src/test",
    parent_id: null,
  };

  it("names a Codex subagent call from its view, never from its JSON input", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "spawnAgent",
        { prompt: "List the files under src/test", receiverThreadIds: [] },
        { kind: "other", view: subagentView }
      ),
    ]);

    const row = screen.getByRole("button");
    expect(row.textContent).toContain("spawnAgent");
    expect(row.textContent).toContain("prompt: List the files under src/test");
    expect(container.textContent).not.toContain('{"');
  });

  it("puts the automatic review on the call it assesses, as its state", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "mcp1",
        null,
        { server: "chassis", tool: "mem_read" },
        {
          kind: "execute",
          view: {
            type: "other",
            label: "chassis · mem_read",
            summary: "path: context/conventions.md",
            parent_id: null,
            review: "approved",
          },
        }
      ),
    ]);

    const row = screen.getByRole("button");
    expect(row.textContent).toContain("Memory · reads");
    expect(row.textContent).toContain("Approved automatically");
    expect(container.querySelector(".review.is-approved")).not.toBeNull();
  });

  it("shows an unknown tool by its title and one input field, with the JSON only once opened", () => {
    const view = {
      type: "other" as const,
      label: "run_sql",
      summary: "query: select * from owners",
      parent_id: null,
    };
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "run_sql",
        { query: "select * from owners" },
        { kind: "other", view }
      ),
    ]);

    const row = screen.getByRole("button");
    expect(row.textContent).toContain("run sql");
    expect(row.textContent).not.toContain("run_sql");
    expect(row.textContent).toContain("query: select * from owners");
    expect(container.textContent).not.toContain('{"');
    fireEvent.click(row);
    expect(container.textContent).toContain('"query": "select * from owners"');
  });
});

describe("ToolCard subagent", () => {
  it("opens the subagent in the panel from its row", () => {
    const openSubagent = vi.fn();
    const node = buildTimeline([
      toolCallEvent(
        1,
        "a1",
        "Agent",
        { description: "List src", prompt: "List every file" },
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
    ])[0] as TimelineToolNode;
    render(
      <RevealToolProvider actions={{ openSubagent, canOpenSubagent: true }}>
        <ToolCard
          node={node}
          summary={SUMMARY}
          runs={[]}
          onOpenRun={() => {}}
        />
      </RevealToolProvider>
    );
    // The row itself is the way in, not an inline expansion.
    fireEvent.click(screen.getByRole("button", { name: /explore/ }));
    expect(openSubagent).toHaveBeenCalledWith("a1");
  });

  it("opens on its prompt, the calls it made and its result", () => {
    const subagentView = {
      type: "subagent" as const,
      label: "explore",
      summary: "description: List src/main files",
      parent_id: null,
    };
    const { container } = renderTool([
      toolCallEvent(
        1,
        "a1",
        "Agent",
        {
          description: "List src/main files",
          prompt: "List every file under src/main",
        },
        { kind: "think", view: subagentView }
      ),
      toolCallEvent(
        2,
        "c1",
        "Bash",
        { command: "find src/main" },
        {
          kind: "execute",
          view: {
            type: "command",
            label: "Bash",
            summary: "command: find src/main",
            parent_id: "a1",
          },
        }
      ),
      toolProgressEvent(3, "a1", "completed", {
        content: [
          { type: "content", content: { type: "text", text: "21 files" } },
        ],
      }),
    ]);

    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("List every file under src/main")).toBeTruthy();
    expect(screen.getByText("find src/main")).toBeTruthy();
    expect(screen.getByText("21 files")).toBeTruthy();
    expect(container.textContent).not.toContain('{"');
  });
});

describe("ToolCard memory tools", () => {
  it("shows a chassis memory call in words everywhere, never the raw name", () => {
    renderTool([
      toolCallEvent(
        1,
        "t1",
        "mcp__chassis__mem_note",
        { text: "use ruff" },
        { kind: "other" }
      ),
      toolProgressEvent(2, "t1", "completed", output("saved")),
    ]);

    expect(screen.getByText("Memory · saves a note")).toBeTruthy();
    expect(screen.queryByText(/mcp__chassis__mem_note/)).toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(document.body.textContent).toContain("Memory · saves a note\n\n");
    expect(document.body.textContent).not.toContain("mcp__");
  });
});

describe("ToolCard chassis tool names", () => {
  it("shows an Antigravity wrapped chassis call by its real name", () => {
    const first = renderTool([
      toolCallEvent(
        1,
        "t1",
        "call_mcp_tool",
        {
          ServerName: "chassis",
          ToolName: "mem_read",
          Arguments: {},
        },
        { kind: "other" }
      ),
      toolProgressEvent(2, "t1", "completed", output("read")),
    ]);
    expect(screen.getByText("Memory · reads")).toBeTruthy();
    expect(first.container.textContent).not.toContain("_");
    first.unmount();

    const second = renderTool([
      toolCallEvent(
        3,
        "t2",
        "call_mcp_tool",
        {
          ServerName: "chassis",
          ToolName: "set_title",
          Arguments: {},
        },
        { kind: "other" }
      ),
      toolProgressEvent(4, "t2", "completed", output("named")),
    ]);
    expect(screen.getByText("Session · sets its title")).toBeTruthy();
    expect(second.container.textContent).not.toContain("_");
  });

  it("shows a todo tool in words, never the raw name", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "mcp__chassis__todo_add",
        { text: "Add it" },
        { kind: "other" }
      ),
      toolProgressEvent(2, "t1", "completed", output("ok")),
    ]);

    expect(screen.getByText("Todo · adds")).toBeTruthy();
    expect(container.textContent).not.toContain("__");
  });

  it("shows ask_user as Asked a question, never the raw name", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "mcp__chassis__ask_user",
        { questions: [] },
        { kind: "other" }
      ),
      toolProgressEvent(2, "t1", "completed", output("asked")),
    ]);

    expect(screen.getByText("Asked a question")).toBeTruthy();
    expect(container.textContent).not.toContain("ask_user");
    expect(container.textContent).not.toContain("__");
  });

  it("shows any other MCP tool readably, never the raw name", () => {
    const view = {
      type: "other" as const,
      label: "mcp__github__create_issue",
      summary: "title: x",
      parent_id: null,
    };
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "mcp__github__create_issue",
        { title: "x" },
        { kind: "other", view }
      ),
    ]);

    expect(screen.getByText("github · create issue")).toBeTruthy();
    expect(container.textContent).not.toContain("__");
    fireEvent.click(screen.getByRole("button"));
    expect(container.textContent).not.toContain("__");
  });
});

describe("a call the agent dropped", () => {
  it("says cancelled, without an exit or a body", () => {
    const { container } = renderTool([
      toolCallEvent(
        1,
        "t1",
        "run_command",
        { CommandLine: "ls" },
        { kind: "execute", status: "failed" }
      ),
    ]);

    expect(screen.getByText("Cancelled")).toBeTruthy();
    expect(screen.queryByText(/exit/)).toBeNull();
    expect(container.querySelector(".tcard__body")).toBeNull();
  });
});
