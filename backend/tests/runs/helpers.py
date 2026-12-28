"""Shared builders and run-directory helpers for the runs tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

TOKEN = "run-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8765
BASE_URL = f"http://127.0.0.1:{PORT}"
WS_BASE_URL = f"ws://127.0.0.1:{PORT}"

RUN_ID = "20261020-100000-S-00001"
LOST_RUN_ID = "20261020-090000-S-00002"
TMUX_RUN_ID = "20261020-080000-S-00003"

DEFAULT_META: dict[str, Any] = {
    "task": "S-00001",
    "kind": "worker",
    "connection": "deepseek",
    "model": "deepseek-v4-flash",
    "cwd": "/projects/demo-api",
    "branch": "feat/S-00001-be-skeleton",
    "tmux": None,
    "pid": None,
    "status": "running",
    "started_at": "2026-10-20T10:00:00+00:00",
    "ended_at": None,
    "parent": "orchestrator",
}


def assistant_line(*blocks: dict[str, Any], parent: str | None = None) -> dict[str, Any]:
    """Build an assistant stream-json line with the given content blocks."""
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": list(blocks)},
        "parent_tool_use_id": parent,
        "timestamp": "2026-10-20T10:00:02.000Z",
    }


def tool_use(block_id: str, name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": block_id, "name": name, "input": tool_input}


def tool_result(
    tool_use_id: str, content: Any, *, is_error: bool = False, parent: str | None = None
) -> dict[str, Any]:
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": tool_use_id,
                    "content": content,
                    "is_error": is_error,
                }
            ],
        },
        "parent_tool_use_id": parent,
        "timestamp": "2026-10-20T10:00:03.000Z",
    }


def event_lines() -> list[dict[str, Any] | str]:
    """Realistic log: init, noise, text+tool_use, tool_result, subagent, result."""
    return [
        {
            "type": "system",
            "subtype": "init",
            "model": "deepseek-v4-flash",
            "session_id": "session-1",
        },
        {"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 3},
        {"type": "system", "subtype": "hook_started", "hook_name": "SessionStart:startup"},
        assistant_line(
            {"type": "text", "text": "Working on it."},
            tool_use("toolu_01", "Bash", {"command": "ls -la", "description": "List files"}),
        ),
        tool_result("toolu_01", "total 0"),
        assistant_line(
            tool_use("toolu_02", "Read", {"file_path": "/tmp/x.py"}),
            parent="toolu_parent",
        ),
        tool_result("toolu_02", [{"type": "text", "text": "print('hi')"}], parent="toolu_parent"),
        '{"type": "assistant", "message": ',
        assistant_line(tool_use("toolu_03", "Bash", {"command": "uv run pytest -q"})),
        tool_result("toolu_03", "API_KEY=sk-abcdefghijklmnopqrstuvwx TOKEN=abc123"),
        {
            "type": "result",
            "subtype": "success",
            "total_cost_usd": 0.1234,
            "num_turns": 4,
            "result": "All checks passed.",
        },
    ]


def write_log(directory: Path, run_id: str, lines: list[dict[str, Any] | str]) -> None:
    parts = [line if isinstance(line, str) else json.dumps(line) for line in lines]
    (directory / f"{run_id}.jsonl").write_text(
        "\n".join(parts) + "\n", encoding="utf-8", newline="\n"
    )


def write_meta(directory: Path, run_id: str, **overrides: Any) -> None:
    data = {"run_id": run_id, **DEFAULT_META, **overrides}
    (directory / f"{run_id}.meta.json").write_text(json.dumps(data), encoding="utf-8", newline="\n")


def dead_pid() -> int:
    """Return the pid of a process that has already exited."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=30)
    return process.pid
