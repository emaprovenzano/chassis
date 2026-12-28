"""Registry behaviour: status reconciliation, tail reads, events."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import (
    LOST_RUN_ID,
    RUN_ID,
    TMUX_RUN_ID,
    assistant_line,
    event_lines,
    tool_use,
    write_meta,
)

from chassis.runs.registry import RunRegistry


def test_list_sorted_by_started_at_desc(registry: RunRegistry) -> None:
    summaries = registry.list()

    assert [summary.run_id for summary in summaries] == [RUN_ID, LOST_RUN_ID, TMUX_RUN_ID]


def test_finished_run_has_cost_turns_now_and_elapsed(registry: RunRegistry) -> None:
    summary = registry.summary(RUN_ID)

    assert summary.effective_status == "done"
    assert summary.cost_usd == pytest.approx(0.1234)
    assert summary.num_turns == 4
    assert summary.now == "Bash: uv run pytest -q"
    assert summary.elapsed_s == pytest.approx(300.0)
    assert summary.repo is None  # missing in older metas
    assert summary.branch == "feat/S-00001-be-skeleton"


def test_dead_pid_marks_running_run_as_lost(registry: RunRegistry) -> None:
    assert registry.summary(LOST_RUN_ID).effective_status == "lost"


def test_events_pair_tool_uses_with_results(registry: RunRegistry) -> None:
    events = registry.events(RUN_ID)

    tool_uses = {
        event.update["toolCallId"]: event
        for event in events
        if event.update and event.update["sessionUpdate"] == "tool_call"
    }
    results = {
        event.update["toolCallId"]: event
        for event in events
        if event.update and event.update["sessionUpdate"] == "tool_call_update"
    }

    assert set(tool_uses) == {"toolu_01", "toolu_02", "toolu_03"}
    assert set(results) == set(tool_uses)
    assert tool_uses["toolu_01"].update["name"] == "Bash"
    assert results["toolu_02"].update["content"][0]["content"]["text"] == "print('hi')"
    assert [event.seq for event in events] == sorted(event.seq for event in events)


def test_events_have_no_thinking_tokens_noise(registry: RunRegistry) -> None:
    events = registry.events(RUN_ID)

    assert events
    # lines 1 and 2 of the fixture are thinking_tokens and hook_started: nothing may come from them
    assert all(event.seq not in (1, 2) for event in events)


def test_events_keep_subagent_messages(registry: RunRegistry) -> None:
    subagent = [
        event for event in registry.events(RUN_ID) if event.parent_tool_call_id == "toolu_parent"
    ]

    assert [event.update["sessionUpdate"] for event in subagent if event.update] == [
        "tool_call",
        "tool_call_update",
    ]
    assert {event.update["toolCallId"] for event in subagent if event.update} == {"toolu_02"}


def test_malformed_line_becomes_system_event(registry: RunRegistry) -> None:
    unparseable = [
        event
        for event in registry.events(RUN_ID)
        if event.update and event.update.get("title") == "unparseable line"
    ]

    assert len(unparseable) == 1
    assert unparseable[0].update["severity"] == "warning"


def test_events_pagination(registry: RunRegistry) -> None:
    page = registry.events(RUN_ID, after_seq=4, limit=2)

    assert [event.seq for event in page] == [5, 6]
    assert registry.events(RUN_ID, after_seq=10) == []


def test_events_of_unknown_run_raise(registry: RunRegistry) -> None:
    with pytest.raises(FileNotFoundError):
        registry.events("20260101-000000-S-00999")


@pytest.mark.parametrize("run_id", ["../x", "a/b", "..\\x", "x" * 129])
def test_invalid_run_id_rejected_everywhere(registry: RunRegistry, run_id: str) -> None:
    with pytest.raises(ValueError):
        registry.summary(run_id)
    with pytest.raises(ValueError):
        registry.events(run_id)


def test_corrupt_meta_is_skipped_by_list(runs_dir: Path, registry: RunRegistry) -> None:
    (runs_dir / "20260101-000000-S-00404.meta.json").write_text(
        "{not json", encoding="utf-8", newline="\n"
    )

    assert {summary.run_id for summary in registry.list()} == {
        RUN_ID,
        LOST_RUN_ID,
        TMUX_RUN_ID,
    }


def test_unknown_meta_fields_are_ignored(registry: RunRegistry) -> None:
    summary = registry.summary(RUN_ID)

    assert not hasattr(summary, "extra_unknown_field")


def test_meta_without_optional_repo(runs_dir: Path, registry: RunRegistry) -> None:
    write_meta(runs_dir, RUN_ID, status="done", ended_at="2026-10-20T10:05:00+00:00")

    assert registry.summary(RUN_ID).repo is None


def test_free_text_ended_at_is_tolerated(runs_dir: Path, registry: RunRegistry) -> None:
    aborted_id = "20260101-000000-S-00406"
    write_meta(runs_dir, aborted_id, status="error", ended_at="aborted: launcher bug")

    summary = registry.summary(aborted_id)

    assert summary.effective_status == "error"
    assert summary.ended_at is None
    assert aborted_id in {item.run_id for item in registry.list()}


def test_tail_reads_only_the_end_of_a_large_file(runs_dir: Path) -> None:
    noise_line = json.dumps({"type": "system", "subtype": "thinking_tokens"}) + "\n"
    tail_line = json.dumps(assistant_line(tool_use("toolu_tail", "Read", {"file_path": "/tail"})))
    with (runs_dir / f"{RUN_ID}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(noise_line * 20000)
        handle.write(tail_line + "\n")

    summary = RunRegistry(runs_dir).summary(RUN_ID)

    assert summary.now == "Read: /tail"
    assert summary.cost_usd is None  # the result line fell outside the 64 KB tail


def test_appended_reader_only_returns_complete_lines(runs_dir: Path, registry: RunRegistry) -> None:
    path = runs_dir / f"{TMUX_RUN_ID}.jsonl"
    offset = path.stat().st_size
    seq = len(event_lines())
    line = json.dumps(assistant_line({"type": "text", "text": "partial"}))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line[:10])

    events, new_seq, new_offset = registry.read_appended(TMUX_RUN_ID, offset, seq)

    assert events == []
    assert new_seq == seq
    assert new_offset == offset
