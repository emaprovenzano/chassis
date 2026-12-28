"""ACP logs: read as ``ChassisEvent`` without translation, and summarized from the tail."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chassis.runs.logline import read_line
from chassis.runs.registry import RunRegistry


def acp_line(**fields: Any) -> str:
    return json.dumps({"source": "acp", "ts": "2026-10-26T10:00:00+00:00", **fields})


def test_an_acp_line_is_taken_as_it_is() -> None:
    update = {
        "sessionUpdate": "agent_message_chunk",
        "content": {"type": "text", "text": "hello"},
    }
    events = read_line(7, acp_line(type="update", update=update))
    assert len(events) == 1
    event = events[0]
    assert event.seq == 7
    assert event.source == "acp"
    assert event.ts == "2026-10-26T10:00:00+00:00"
    assert event.update == update
    assert event.permission is None


def test_the_line_index_wins_over_a_stored_seq() -> None:
    events = read_line(
        3, acp_line(seq=99, type="update", update={"sessionUpdate": "plan", "entries": []})
    )
    assert events[0].seq == 3


def test_an_unknown_acp_type_becomes_a_warning_notice() -> None:
    events = read_line(0, acp_line(type="not-an-event"))
    assert events[0].source == "acp"
    assert events[0].type == "update"
    assert events[0].update["sessionUpdate"] == "notice"
    assert events[0].update["severity"] == "warning"


def test_a_claude_line_still_goes_through_the_translator() -> None:
    events = read_line(
        0,
        json.dumps({"type": "system", "subtype": "init", "model": "deepseek-v4-flash"}),
    )
    assert events[0].source == "claude"
    assert events[0].type == "init"


def test_a_malformed_line_is_still_a_notice() -> None:
    events = read_line(0, "{not json")
    assert events[0].type == "update"
    assert events[0].update["title"] == "unparseable line"


def _write_run(runs: Path, lines: list[str]) -> str:
    run_id = "S-20261026-100000-acp"
    (runs / f"{run_id}.meta.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "task": "acp",
                "kind": "session",
                "connection": "fake-acp",
                "model": "fake-model-1",
                "cwd": "/w/proj",
                "status": "running",
                "started_at": "2026-10-26T10:00:00+00:00",
                "permission_mode": "default",
                "engine_session_id": "fake-acp-session",
            }
        ),
        encoding="utf-8",
        newline="\n",
    )
    (runs / f"{run_id}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return run_id


def test_the_registry_reads_acp_events_and_the_tail_state(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    run_id = _write_run(
        runs,
        [
            acp_line(
                type="update",
                update={
                    "sessionUpdate": "tool_call",
                    "toolCallId": "call-1",
                    "title": "Read notes.md",
                    "status": "in_progress",
                },
            ),
            acp_line(
                type="update",
                update={
                    "sessionUpdate": "usage_update",
                    "used": 500,
                    "size": 1000,
                    "cost": {"amount": 0.02, "currency": "USD"},
                },
            ),
        ],
    )
    registry = RunRegistry(runs)

    summary = registry.summary(run_id)
    assert summary.now == "Read notes.md"
    assert summary.cost_usd == 0.02
    assert summary.context_tokens == 500
    assert summary.context_window == 1000
    assert summary.num_turns is None

    found = registry.events(run_id)
    assert [event.source for event in found] == ["acp", "acp"]
    assert found[0].update["sessionUpdate"] == "tool_call"

    # The tool call completes: nothing is "now" any more, the cost stays.
    with (runs / f"{run_id}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            acp_line(
                type="update",
                update={
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "call-1",
                    "status": "completed",
                },
            )
            + "\n"
        )
    summary = registry.summary(run_id)
    assert summary.now is None
    assert summary.cost_usd == 0.02


def test_acp_events_are_redacted_when_read(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    run_id = _write_run(
        runs,
        [
            acp_line(
                type="update",
                update={
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "token=super-secret-value"},
                },
            )
        ],
    )
    found = RunRegistry(runs).events(run_id)
    text = found[0].update["content"]["text"]
    assert "super-secret-value" not in text
    assert "***" in text
