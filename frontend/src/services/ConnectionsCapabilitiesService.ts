import type {
  EngineCapabilities,
  PermissionMode,
} from "@/globals/ts/types/DataInterfaces";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";

/**
 * What a connection's agent can do. An older backend (or an unknown connection still loading) gets
 * the Claude defaults, so nothing that works today disappears because a field is missing.
 */
const DEFAULT_CAPABILITIES: EngineCapabilities = {
  fork: true,
  resume: true,
  mcp_http: true,
  system_prompt: false,
  modes: [],
  permission_modes: ["default", "acceptEdits", "auto"],
  write_guard: "hook",
  auto_review: false,
};

export function connectionCapabilities(
  connection?: ConnectionInfo | null
): EngineCapabilities {
  return connection?.capabilities ?? DEFAULT_CAPABILITIES;
}

/** The permission modes the agent really has; an unknown connection gets all three. */
export function permissionModesOf(
  connections: ConnectionInfo[],
  connectionId: string | null
): PermissionMode[] {
  const connection = connections.find((row) => row.id === connectionId);
  return (
    connection?.capabilities?.permission_modes ??
    DEFAULT_CAPABILITIES.permission_modes
  );
}

/** Fork is offered only when the agent advertised it. */
export function canFork(connection?: ConnectionInfo | null): boolean {
  return connectionCapabilities(connection).fork;
}

/**
 * A ``policy`` guard is the agent's own permission config, not a sandbox: the UI must say so.
 * A ``hook`` guard is a real intercept (Claude's PreToolUse).
 */
export function policyOnly(connection?: ConnectionInfo | null): boolean {
  return connectionCapabilities(connection).write_guard === "policy";
}
