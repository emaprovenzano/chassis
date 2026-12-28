"""chassis-mem over real stdio via the MCP SDK client."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

TOOLS = {
    "mem_list",
    "mem_read",
    "mem_search",
    "mem_write",
    "mem_str_replace",
    "mem_append",
    "mem_forget",
    "mem_note",
    "mem_pending",
    "spec_archive",
    "todo_list",
    "todo_add",
    "todo_move",
    "todo_prio",
}


def test_stdio_lists_tools_and_roundtrips(tmp_path: Path) -> None:
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-mem-mcp01"\n', encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "profile.md").write_text(
        "- hello [stated]\n", encoding="utf-8", newline="\n"
    )
    subprocess.run(["git", "-C", str(meta), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(meta), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(meta), "config", "user.name", "t"], check=True)

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "chassis.cli", "mem", "mcp", "--meta-dir", str(meta)],
    )

    async def scenario() -> None:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert {t.name for t in listed.tools} == TOOLS
            for tool in listed.tools:  # memory is written in English whatever the user speaks
                if tool.name in ("mem_write", "mem_str_replace", "mem_append"):
                    assert "in English whatever language the user speaks" in tool.description

            res = await session.call_tool("mem_list", {})
            assert not res.is_error
            entries = json.loads(res.content[0].text)
            assert entries[0]["path"] == "profile.md"

            res = await session.call_tool(
                "mem_write", {"path": "topics/t.md", "content": "- a [stated]\n"}
            )
            assert not res.is_error
            assert json.loads(res.content[0].text)["committed"] is True

            res = await session.call_tool(
                "mem_write", {"path": "topics/t.md", "content": "x", "version": "stale"}
            )
            assert res.is_error
            assert json.loads(res.content[0].text)["error"] == "conflict"

            res = await session.call_tool("mem_write", {"path": "../x.md", "content": "x"})
            assert res.is_error

    anyio.run(scenario)
