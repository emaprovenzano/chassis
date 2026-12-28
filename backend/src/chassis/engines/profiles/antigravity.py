"""The Antigravity (``agy``) profile."""

from __future__ import annotations

from typing import Any

from ...acp.fields import CALL_MCP_TOOL
from ...tools.registry import HTTP_SERVER_NAME, HTTP_TOOL_NAMES
from .base import HarnessProfile

#: The two permission modes agy names differently; its ``auto`` is never used.
MODE_IDS = {"default": "default", "acceptEdits": "accept-edits"}


class AntigravityProfile(HarnessProfile):
    """Antigravity's own mode ids and its wrapped chassis tool calls."""

    def mode_id(self, mode: str, modes: tuple[str, ...]) -> str | None:
        """``default`` and ``accept-edits``, each only when agy offers that id."""
        mapped = MODE_IDS.get(mode)
        return mapped if mapped is not None and mapped in modes else None

    def own_tool(self, tool_call: dict[str, Any] | None) -> str | None:
        """The chassis tool a ``call_mcp_tool`` runs; any other call is the agent's own."""
        if not isinstance(tool_call, dict) or tool_call.get("name") != CALL_MCP_TOOL:
            return None
        raw_input = tool_call.get("rawInput")
        if not isinstance(raw_input, dict) or raw_input.get("ServerName") != HTTP_SERVER_NAME:
            return None
        tool = raw_input.get("ToolName")
        return tool if isinstance(tool, str) and tool in HTTP_TOOL_NAMES else None
