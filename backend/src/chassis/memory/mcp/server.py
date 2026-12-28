"""stdio MCP server ``chassis-mem``: memory and todo tools, JSON in/out, errors as ``is_error``.

The handlers live in ``chassis.tools.registry`` (one registry for every transport); this module
keeps the stdio entry point and the shape it always had.
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from ...tools.registry import STDIO_SERVER_NAME, default_staging_path, memory_context
from ...tools.server import build_server_for_context
from ..usermem import UserMemory

SERVER_NAME = STDIO_SERVER_NAME


def build_server(
    meta_dir: Path,
    staging_path: Path | None = None,
    root: Path | None = None,
    user: UserMemory | None = None,
    instructions: str | None = None,
) -> MCPServer:
    """The stdio server for sessions opened outside chassis: all memory and todo tools."""
    ctx = memory_context(meta_dir, staging_path, root, user)
    return build_server_for_context(ctx, name=SERVER_NAME, instructions=instructions)


def run_stdio(
    meta_dir: Path,
    staging_path: Path | None = None,
    root: Path | None = None,
    user: UserMemory | None = None,
    instructions: str | None = None,
) -> None:
    build_server(meta_dir, staging_path, root, user, instructions).run("stdio")


__all__ = ["SERVER_NAME", "build_server", "default_staging_path", "run_stdio"]
