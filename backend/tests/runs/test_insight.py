"""Context usage and subagents derived from run logs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chassis.connections.catalog import ConnectionCatalog
from chassis.runs.registry import RunRegistry


def write_run(runs: Path, run_id: str, lines: list[dict[str, Any]], model: str = "opus") -> None:
    meta = {
        "run_id": run_id,
        "task": "t",
        "kind": "session",
        "connection": "claude-pro",
        "model": model,
        "cwd": "/tmp",
        "status": "idle",
        "started_at": "2026-10-20T10:00:00+00:00",
    }
    (runs / f"{run_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    append(runs, run_id, lines)


def append(runs: Path, run_id: str, lines: list[dict[str, Any]]) -> None:
    with (runs / f"{run_id}.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line) + "\n")


def assistant(
    content: list[dict[str, Any]],
    usage: dict[str, int] | None = None,
    parent: str | None = None,
    ts: str | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if usage is not None:
        message["usage"] = usage
    line: dict[str, Any] = {"type": "assistant", "message": message, "parent_tool_use_id": parent}
    if ts is not None:
        line["timestamp"] = ts
    return line


def task_use(tool_use_id: str, description: str = "do it") -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": tool_use_id,
        "name": "Task",
        "input": {"description": description, "subagent_type": "Explore", "prompt": "p"},
    }


def tool_result(
    tool_use_id: str,
    is_error: bool = False,
    parent: str | None = None,
    ts: str | None = None,
) -> dict[str, Any]:
    block = {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": "ok",
        "is_error": is_error,
    }
    line: dict[str, Any] = {
        "type": "user",
        "message": {"role": "user", "content": [block]},
        "parent_tool_use_id": parent,
    }
    if ts is not None:
        line["timestamp"] = ts
    return line


def test_context_tokens_from_last_top_level_assistant(tmp_path: Path) -> None:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 90}
    write_run(
        tmp_path,
        "r1",
        [
            assistant([{"type": "text", "text": "a"}], {"input_tokens": 1}),
            assistant([{"type": "text", "text": "b"}], usage),
            assistant([{"type": "text", "text": "sub"}], {"input_tokens": 99999}, parent="toolu_x"),
        ],
    )
    summary = RunRegistry(tmp_path).summary("r1")
    assert summary.context_tokens == 1100
    assert summary.context_window == 200_000


def test_context_window_defaults_and_overrides(tmp_path: Path) -> None:
    write_run(tmp_path, "big", [], model="opus[1m]")
    write_run(tmp_path, "ds", [], model="deepseek-v4-flash")
    registry = RunRegistry(tmp_path)
    assert registry.summary("big").context_window == 1_000_000
    assert registry.summary("ds").context_window == 128_000
    assert registry.summary("big").context_tokens is None

    connections = tmp_path / "connections.toml"
    connections.write_text(
        "[connections.claude-pro]\ncontext_windows = { opus = 500000 }\n",
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(connections)
    configured = RunRegistry(tmp_path, catalog.context_window)
    assert configured.summary("big").context_window == 1_000_000
    write_run(tmp_path, "custom", [], model="opus")
    assert configured.summary("custom").context_window == 500_000


def test_subagents_top_level_only_and_status(tmp_path: Path) -> None:
    write_run(
        tmp_path,
        "r2",
        [
            {"type": "system", "subtype": "init"},
            assistant(
                [task_use("t1", "first"), task_use("t2", "second")],
                ts="2026-10-20T10:00:01Z",
            ),
            assistant([task_use("nested", "inside")], parent="t1"),
            tool_result("t1", ts="2026-10-20T10:01:30Z"),
            tool_result("nested", parent="t1"),
        ],
    )
    registry = RunRegistry(tmp_path)
    subagents = registry.summary("r2").subagents
    assert subagents is not None
    assert [s.tool_use_id for s in subagents] == ["t1", "t2"]
    assert [s.status for s in subagents] == ["done", "running"]
    assert subagents[0].name == "Explore"
    assert subagents[0].description == "first"
    assert subagents[0].started_seq == 1
    # The log line's own timestamps: when it started, and when it ended.
    assert subagents[0].started_at == "2026-10-20T10:00:01Z"
    assert subagents[0].ended_at == "2026-10-20T10:01:30Z"
    assert subagents[1].started_at == "2026-10-20T10:00:01Z"
    assert subagents[1].ended_at is None

    append(tmp_path, "r2", [tool_result("t2", is_error=True, ts="2026-10-20T10:02:00Z")])
    updated = registry.summary("r2").subagents
    assert updated is not None
    assert [s.status for s in updated] == ["done", "error"]
    assert updated[1].ended_at == "2026-10-20T10:02:00Z"


def test_a_log_without_timestamps_leaves_the_subagent_times_unset(tmp_path: Path) -> None:
    write_run(tmp_path, "r4", [assistant([task_use("t1")]), tool_result("t1")])
    (agent,) = RunRegistry(tmp_path).summary("r4").subagents or []
    assert agent.started_at is None and agent.ended_at is None


def test_incremental_ignores_partial_line(tmp_path: Path) -> None:
    write_run(tmp_path, "r3", [assistant([task_use("t1")])])
    registry = RunRegistry(tmp_path)
    assert registry.summary("r3").subagents is not None
    with (tmp_path / "r3.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(tool_result("t1"))[:20])
    first = registry.summary("r3").subagents
    assert first is not None and first[0].status == "running"
    with (tmp_path / "r3.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(tool_result("t1"))[20:] + "\n")
    done = registry.summary("r3").subagents
    assert done is not None and done[0].status == "done"


def test_agent_tool_name_is_a_subagent(tmp_path: Path) -> None:
    block = {"type": "tool_use", "id": "a1", "name": "Agent", "input": {"description": "d"}}
    write_run(tmp_path, "r4", [assistant([block])])
    subagents = RunRegistry(tmp_path).summary("r4").subagents
    assert subagents is not None
    assert subagents[0].name == "Agent"
