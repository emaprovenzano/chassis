import type { ToolView } from "@/globals/ts/types/DataInterfaces";

// Tools of chassis's own MCP servers: Claude and Codex name them `mcp__<server>__<tool>`,
// OpenCode `<server>_<tool>`; the servers are "chassis" (HTTP) and "chassis-mem" (stdio).
const CHASSIS_TOOL = /^(?:mcp__chassis(?:-mem)?__|chassis(?:-mem)?_)([a-z_]+)$/;

const MEMORY_VERBS: Record<string, string> = {
  mem_read: "runs:memoryTool.read",
  mem_list: "runs:memoryTool.list",
  mem_search: "runs:memoryTool.search",
  mem_write: "runs:memoryTool.write",
  mem_append: "runs:memoryTool.append",
  mem_str_replace: "runs:memoryTool.edit",
  mem_note: "runs:memoryTool.note",
  mem_pending: "runs:memoryTool.pending",
  mem_forget: "runs:memoryTool.forget",
};

const CHASSIS_TOOL_KEYS: Record<string, { group: string; verb: string }> = {
  todo_list: {
    group: "runs:chassisTool.todo",
    verb: "runs:chassisTool.todoList",
  },
  todo_add: {
    group: "runs:chassisTool.todo",
    verb: "runs:chassisTool.todoAdd",
  },
  todo_move: {
    group: "runs:chassisTool.todo",
    verb: "runs:chassisTool.todoMove",
  },
  todo_prio: {
    group: "runs:chassisTool.todo",
    verb: "runs:chassisTool.todoPrio",
  },
  spec_archive: {
    group: "runs:chassisTool.spec",
    verb: "runs:chassisTool.specArchive",
  },
  set_title: {
    group: "runs:chassisTool.session",
    verb: "runs:chassisTool.setTitle",
  },
  list_sessions: {
    group: "runs:chassisTool.session",
    verb: "runs:chassisTool.listSessions",
  },
  list_connections: {
    group: "runs:chassisTool.session",
    verb: "runs:chassisTool.listConnections",
  },
  list_project_leads: {
    group: "runs:chassisTool.session",
    verb: "runs:chassisTool.listLeads",
  },
  send_message: {
    group: "runs:chassisTool.channel",
    verb: "runs:chassisTool.send",
  },
  close_channel: {
    group: "runs:chassisTool.channel",
    verb: "runs:chassisTool.close",
  },
  ask_user: {
    group: "runs:chassisTool.question",
    verb: "runs:chassisTool.ask",
  },
  checkpoint: {
    group: "runs:chassisTool.checkpoint",
    verb: "runs:chassisTool.runChecks",
  },
  report_done: {
    group: "runs:chassisTool.worker",
    verb: "runs:chassisTool.report",
  },
  close_worker: {
    group: "runs:chassisTool.worker",
    verb: "runs:chassisTool.closeWorker",
  },
};

/** i18n key of the verb of a chassis memory tool call, or null for any other tool. */
export function memoryToolVerbKey(name: string | null): string | null {
  const match = name ? CHASSIS_TOOL.exec(name) : null;
  if (!match || !match[1].startsWith("mem_")) {
    return null;
  }
  return MEMORY_VERBS[match[1]] ?? null;
}

/** i18n keys of the group and verb of any chassis tool call, or null for another tool. */
export function chassisToolKeys(
  name: string | null
): { group: string; verb: string } | null {
  const match = name ? CHASSIS_TOOL.exec(name) : null;
  if (!match) {
    return null;
  }
  const tool = match[1];
  if (tool.startsWith("mem_")) {
    const verb = MEMORY_VERBS[tool];
    return verb ? { group: "runs:memoryTool.label", verb } : null;
  }
  return CHASSIS_TOOL_KEYS[tool] ?? null;
}

/** A readable name for any other tool: `mcp__server__tool` or `mcp.server.tool`, no `_` left. */
export function readableToolName(label: string): string {
  const serverTool =
    /^mcp__(.+?)__(.+)$/.exec(label) ?? /^mcp\.([^.]+)\.(.+)$/.exec(label);
  const named = serverTool ? `${serverTool[1]} · ${serverTool[2]}` : label;
  return named.replaceAll("_", " ");
}

/**
 * The name a tool call goes by. Antigravity's `call_mcp_tool` gets `mcp__<server>__<tool>` from
 * its `ServerName` and `ToolName`; Codex's unnamed call gets the same from `server` and `tool`
 * only when the view already names it `<server> · <tool>`; any other call keeps its own name.
 */
export function toolCallName(call: {
  name: string | null;
  rawInput: Record<string, unknown> | null;
  view: ToolView | null;
}): string | null {
  if (call.name === "call_mcp_tool") {
    const server = call.rawInput?.ServerName;
    const tool = call.rawInput?.ToolName;
    if (
      typeof server === "string" &&
      server &&
      typeof tool === "string" &&
      tool
    ) {
      return `mcp__${server}__${tool}`;
    }
  }
  if (call.name === null) {
    const server = call.rawInput?.server;
    const tool = call.rawInput?.tool;
    if (
      typeof server === "string" &&
      server &&
      typeof tool === "string" &&
      tool &&
      call.view?.label === `${server} · ${tool}`
    ) {
      return `mcp__${server}__${tool}`;
    }
  }
  return call.name;
}
