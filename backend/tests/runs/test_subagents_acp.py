"""Subagents in the session card, from real ACP lines of the three agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chassis.runs.registry import RunRegistry

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "agents"


def lines(name: str) -> list[dict[str, Any]]:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def write_run(
    runs: Path, run_id: str, payloads: list[dict[str, Any]], *, status: str = "running"
) -> None:
    meta = {
        "run_id": run_id,
        "task": "t",
        "kind": "session",
        "connection": "c",
        "model": "m",
        "cwd": "/tmp",
        "status": status,
        "started_at": "2026-12-03T16:00:00+00:00",
    }
    (runs / f"{run_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    append(runs, run_id, payloads)


def append(runs: Path, run_id: str, payloads: list[dict[str, Any]]) -> None:
    with (runs / f"{run_id}.jsonl").open("a", encoding="utf-8") as handle:
        for payload in payloads:
            handle.write(json.dumps(payload) + "\n")


def agents(tmp_path: Path, run_id: str) -> list[tuple[str, str, str]]:
    summary = RunRegistry(tmp_path).summary(run_id)
    return [(a.name, a.status, a.description) for a in summary.subagents or []]


def turn_end(ts: str = "2026-12-03T21:00:10+00:00") -> dict[str, Any]:
    return {
        "source": "acp",
        "ts": ts,
        "type": "turn_end",
        "turn": {"stopReason": "end_turn", "is_error": False, "text": None},
    }


def parent_note(text: str = "Il subagente ha finito", ts: str = "2026-12-03T21:00:12+00:00"):
    return {
        "source": "acp",
        "ts": ts,
        "type": "update",
        "update": {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": text},
        },
    }


def test_claude_subagents_run_and_end_on_their_own_call(tmp_path: Path) -> None:
    payloads = lines("claude-subagents.jsonl")
    write_run(tmp_path, "r1", payloads)

    found = agents(tmp_path, "r1")
    assert [name for name, _, _ in found] == ["Explore", "Explore"]
    assert [status for _, status, _ in found] == ["done", "done"]
    assert found[0][2] == "List src/main files"

    # Only the two launches: both are still running, named by the type the update gave.
    write_run(tmp_path, "r2", payloads[:2])
    assert [(name, status) for name, status, _ in agents(tmp_path, "r2")] == [("Agent", "running")]


def test_codex_spawn_does_not_end_a_child_and_wait_does(tmp_path: Path) -> None:
    payloads = lines("codex-subagents.jsonl")
    # The two spawns and their completions: "completed" only means the child was launched.
    write_run(tmp_path, "c1", payloads[:4])
    assert [(name, status) for name, status, _ in agents(tmp_path, "c1")] == [
        ("subagent", "running"),
        ("subagent", "running"),
    ]
    assert agents(tmp_path, "c1")[0][2].startswith("Elenca tutti i file sotto src/test")

    # The first wait reports one child done, the other still pending.
    append(tmp_path, "c1", payloads[4:7])
    assert [status for _, status, _ in agents(tmp_path, "c1")] == ["done", "running"]

    append(tmp_path, "c1", payloads[7:])
    assert [status for _, status, _ in agents(tmp_path, "c1")] == ["done", "done"]


def test_the_live_summary_of_two_background_children_says_both_done(tmp_path: Path) -> None:
    """A sanitised real run: the parent resumed after the turn, both children done."""
    write_run(tmp_path, "o2", lines("opencode-live-summary.jsonl"), status="idle")

    summary = RunRegistry(tmp_path).summary("o2")

    assert [(agent.name, agent.status) for agent in summary.subagents or []] == [
        ("explore", "done"),
        ("explore", "done"),
    ]
    assert [agent.description for agent in summary.subagents or []] == [
        "Count files in src/main",
        "Count files in src/test",
    ]
    assert [agent.ended_at for agent in summary.subagents or []] == [
        "2026-12-05T12:32:14.298414+00:00",
        "2026-12-05T12:32:14.298414+00:00",
    ]


def test_opencode_children_end_when_the_parent_resumes_after_a_turn(tmp_path: Path) -> None:
    payloads = lines("opencode-subagents.jsonl")
    write_run(tmp_path, "o1", payloads)
    found = agents(tmp_path, "o1")
    assert [(name, status) for name, status, _ in found] == [
        ("explore", "running"),
        ("explore", "running"),
    ]
    assert found[0][2] == "Elenca file src/main"

    # No end event of its own: the parent's turn ends, then it answers on its own (the
    # background result), and the children are done with the time of that first event.
    append(tmp_path, "o1", [turn_end()])
    assert [status for _, status, _ in agents(tmp_path, "o1")] == ["running", "running"]
    append(tmp_path, "o1", [parent_note()])
    summary = RunRegistry(tmp_path).summary("o1")
    assert [agent.status for agent in summary.subagents or []] == ["done", "done"]
    assert [agent.ended_at for agent in summary.subagents or []] == [
        "2026-12-03T21:00:12+00:00",
        "2026-12-03T21:00:12+00:00",
    ]


def test_a_new_user_turn_does_not_end_an_opencode_child(tmp_path: Path) -> None:
    payloads = lines("opencode-subagents.jsonl")
    write_run(tmp_path, "o2", payloads)
    append(
        tmp_path,
        "o2",
        [
            turn_end(),
            {
                "source": "acp",
                "ts": "2026-12-03T21:00:11+00:00",
                "type": "update",
                "update": {
                    "sessionUpdate": "user_message_chunk",
                    "content": {"type": "text", "text": "e poi?"},
                },
            },
        ],
    )

    assert [status for _, status, _ in agents(tmp_path, "o2")] == ["running", "running"]


def test_a_finished_run_closes_a_child_that_never_reported(tmp_path: Path) -> None:
    write_run(tmp_path, "o3", lines("opencode-subagents.jsonl"), status="done")

    assert [status for _, status, _ in agents(tmp_path, "o3")] == ["stopped", "stopped"]
