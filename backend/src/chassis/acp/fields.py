"""The tool-input fields that name a command or an MCP call, whatever the agent calls them.

ACP leaves the shape of a tool input to each adapter: the same idea arrives as ``command``,
``CommandLine`` or ``cmd``, and an MCP call as ``{server, tool, arguments}`` or
``{ServerName, ToolName, Arguments}``. These helpers read both without naming an agent.
"""

from __future__ import annotations

from typing import Any

COMMAND_FIELDS = ("command", "CommandLine", "cmd")
CWD_FIELDS = ("cwd", "Cwd", "workdir")
#: The tool Antigravity wraps every MCP call in.
CALL_MCP_TOOL = "call_mcp_tool"


def command_of(raw_input: dict[str, Any] | None) -> str | list[str] | None:
    """The command this input runs: a non-empty string or list of strings, exactly as sent;
    ``None`` when two fields hold different commands."""
    if not isinstance(raw_input, dict):
        return None
    found: list[str | list[str]] = []
    for field in COMMAND_FIELDS:
        value = raw_input.get(field)
        if (isinstance(value, str) and value.strip()) or (
            isinstance(value, list) and value and all(isinstance(piece, str) for piece in value)
        ):
            found.append(value)
    if not found:
        return None
    first = found[0]
    if any(command != first for command in found[1:]):
        return None
    return first


def cwd_of(raw_input: dict[str, Any] | None) -> tuple[bool, Any]:
    """The working folder this input names: ``(False, None)`` when its fields disagree."""
    if not isinstance(raw_input, dict):
        return True, None
    present = [raw_input[field] for field in CWD_FIELDS if field in raw_input]
    if not present:
        return True, None
    first = present[0]
    if any(value != first for value in present[1:]):
        return False, None
    return True, first


def wrapped_mcp_call(
    name: str | None, raw_input: dict[str, Any] | None
) -> tuple[str, str, dict[str, Any]] | None:
    """``(server, tool, arguments)`` of Antigravity's wrapped ``call_mcp_tool``, else ``None``."""
    if name != CALL_MCP_TOOL or not isinstance(raw_input, dict):
        return None
    server = raw_input.get("ServerName")
    tool = raw_input.get("ToolName")
    if isinstance(server, str) and server and isinstance(tool, str) and tool:
        arguments = raw_input.get("Arguments")
        return server, tool, arguments if isinstance(arguments, dict) else {}
    return None


def codex_mcp_call(update: dict[str, Any]) -> tuple[str, str, dict[str, Any]] | None:
    """``(server, tool, arguments)`` of a Codex MCP call (no ``name``, titled ``mcp.s.t``)."""
    name = update.get("name")
    if isinstance(name, str) and name:
        return None
    meta = update.get("_meta")
    if not isinstance(meta, dict) or meta.get("is_mcp_tool_call") is not True:
        return None
    raw_input = update.get("rawInput")
    if not isinstance(raw_input, dict):
        return None
    server = raw_input.get("server")
    tool = raw_input.get("tool")
    if not (isinstance(server, str) and server and isinstance(tool, str) and tool):
        return None
    if update.get("title") != f"mcp.{server}.{tool}":
        return None
    arguments = raw_input.get("arguments")
    return server, tool, arguments if isinstance(arguments, dict) else {}
