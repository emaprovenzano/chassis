import { describe, expect, it } from "vitest";
import {
  chassisToolKeys,
  memoryToolVerbKey,
  readableToolName,
  toolCallName,
} from "./ChassisToolUtils";

describe("memoryToolVerbKey", () => {
  it("recognises the names Claude, Codex and OpenCode send", () => {
    expect(memoryToolVerbKey("mcp__chassis__mem_note")).toBe(
      "runs:memoryTool.note"
    );
    expect(memoryToolVerbKey("mcp__chassis-mem__mem_read")).toBe(
      "runs:memoryTool.read"
    );
    expect(memoryToolVerbKey("chassis_mem_str_replace")).toBe(
      "runs:memoryTool.edit"
    );
    expect(memoryToolVerbKey("chassis-mem_mem_pending")).toBe(
      "runs:memoryTool.pending"
    );
  });

  it("ignores other tools and unknown mem_ names", () => {
    expect(memoryToolVerbKey("Bash")).toBeNull();
    expect(memoryToolVerbKey(null)).toBeNull();
    expect(memoryToolVerbKey("mcp__other__mem_read")).toBeNull();
    expect(memoryToolVerbKey("mcp__chassis__mem_unknown")).toBeNull();
  });
});

const ROWS: [string, string, string][] = [
  ["mem_read", "runs:memoryTool.label", "runs:memoryTool.read"],
  ["mem_list", "runs:memoryTool.label", "runs:memoryTool.list"],
  ["mem_search", "runs:memoryTool.label", "runs:memoryTool.search"],
  ["mem_write", "runs:memoryTool.label", "runs:memoryTool.write"],
  ["mem_append", "runs:memoryTool.label", "runs:memoryTool.append"],
  ["mem_str_replace", "runs:memoryTool.label", "runs:memoryTool.edit"],
  ["mem_note", "runs:memoryTool.label", "runs:memoryTool.note"],
  ["mem_pending", "runs:memoryTool.label", "runs:memoryTool.pending"],
  ["mem_forget", "runs:memoryTool.label", "runs:memoryTool.forget"],
  ["todo_list", "runs:chassisTool.todo", "runs:chassisTool.todoList"],
  ["todo_add", "runs:chassisTool.todo", "runs:chassisTool.todoAdd"],
  ["todo_move", "runs:chassisTool.todo", "runs:chassisTool.todoMove"],
  ["todo_prio", "runs:chassisTool.todo", "runs:chassisTool.todoPrio"],
  ["spec_archive", "runs:chassisTool.spec", "runs:chassisTool.specArchive"],
  ["set_title", "runs:chassisTool.session", "runs:chassisTool.setTitle"],
  [
    "list_sessions",
    "runs:chassisTool.session",
    "runs:chassisTool.listSessions",
  ],
  [
    "list_connections",
    "runs:chassisTool.session",
    "runs:chassisTool.listConnections",
  ],
  [
    "list_project_leads",
    "runs:chassisTool.session",
    "runs:chassisTool.listLeads",
  ],
  ["send_message", "runs:chassisTool.channel", "runs:chassisTool.send"],
  ["close_channel", "runs:chassisTool.channel", "runs:chassisTool.close"],
  ["ask_user", "runs:chassisTool.question", "runs:chassisTool.ask"],
  ["checkpoint", "runs:chassisTool.checkpoint", "runs:chassisTool.runChecks"],
  ["report_done", "runs:chassisTool.worker", "runs:chassisTool.report"],
  ["close_worker", "runs:chassisTool.worker", "runs:chassisTool.closeWorker"],
];

describe("chassisToolKeys", () => {
  it("names every chassis tool in both name forms", () => {
    for (const [tool, group, verb] of ROWS) {
      for (const name of [`mcp__chassis__${tool}`, `chassis_${tool}`]) {
        expect(chassisToolKeys(name)).toEqual({ group, verb });
      }
    }
  });

  it("ignores other tools", () => {
    expect(chassisToolKeys("mcp__other__todo_add")).toBeNull();
    expect(chassisToolKeys("Bash")).toBeNull();
    expect(chassisToolKeys(null)).toBeNull();
  });
});

describe("readableToolName", () => {
  it("turns an MCP name and underscores into words", () => {
    expect(readableToolName("mcp__github__create_issue")).toBe(
      "github · create issue"
    );
    expect(readableToolName("mcp.altro.list_issues")).toBe(
      "altro · list issues"
    );
    expect(readableToolName("web_fetch")).toBe("web fetch");
    expect(readableToolName("Bash")).toBe("Bash");
    expect(readableToolName("Read")).toBe("Read");
  });
});

describe("toolCallName", () => {
  it("reads the wrapped MCP call of Antigravity and the Claude name alike", () => {
    expect(
      toolCallName({
        name: "call_mcp_tool",
        rawInput: {
          ServerName: "chassis",
          ToolName: "mem_read",
          Arguments: {},
        },
        view: null,
      })
    ).toBe("mcp__chassis__mem_read");
    expect(
      toolCallName({
        name: "x",
        rawInput: { server: "chassis", tool: "todo_add" },
        view: {
          type: "other",
          label: "chassis · todo_add",
          summary: "",
          parent_id: null,
        },
      })
    ).toBe("x");
    expect(
      toolCallName({
        name: "x",
        rawInput: { ServerName: "chassis", ToolName: "todo_add" },
        view: null,
      })
    ).toBe("x");
    expect(
      toolCallName({
        name: "mcp__chassis__set_title",
        rawInput: { title: "t" },
        view: null,
      })
    ).toBe("mcp__chassis__set_title");
    expect(toolCallName({ name: "Read", rawInput: null, view: null })).toBe(
      "Read"
    );
    expect(
      toolCallName({
        name: "call_mcp_tool",
        rawInput: { ServerName: "" },
        view: null,
      })
    ).toBe("call_mcp_tool");
  });

  it("reads a Codex unnamed call only when the view names its server and tool", () => {
    expect(
      toolCallName({
        name: null,
        rawInput: { server: "chassis", tool: "todo_add", arguments: {} },
        view: {
          type: "other",
          label: "chassis · todo_add",
          summary: "",
          parent_id: null,
        },
      })
    ).toBe("mcp__chassis__todo_add");
    expect(
      toolCallName({
        name: null,
        rawInput: { server: "chassis", tool: "todo_add" },
        view: { type: "other", label: "Bash", summary: "", parent_id: null },
      })
    ).toBeNull();
  });

  it("gives the chassis keys of an agy memory call", () => {
    const name = toolCallName({
      name: "call_mcp_tool",
      rawInput: {
        ServerName: "chassis",
        ToolName: "mem_read",
        Arguments: {},
      },
      view: null,
    });
    expect(chassisToolKeys(name)).toEqual({
      group: "runs:memoryTool.label",
      verb: "runs:memoryTool.read",
    });
  });
});
