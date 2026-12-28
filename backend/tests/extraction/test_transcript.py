"""The excerpt of a run log: turns, tool results, the cursor and the size cap."""

from __future__ import annotations

from pathlib import Path

from extraction_helpers import acp, agent, tool, turn, turn_end, user, write_log

from chassis.extraction import transcript


def test_the_excerpt_holds_user_tools_and_the_final_answer(tmp_path: Path) -> None:
    log = tmp_path / "S-1.jsonl"
    write_log(log, [user("fix the parser"), agent("looking"), *tool("a", "Read parser.py", "def f"),
                    agent("fixed it"), turn_end()])  # fmt: skip

    excerpt = transcript.read(log, "S-1", 0, final=True)

    assert excerpt.text == (
        "USER: fix the parser\nTOOL: Read parser.py -> def f\nASSISTANT: fixed it"
    )
    assert (excerpt.turns, excerpt.tool_calls, excerpt.end, excerpt.more) == (1, 1, 6, False)


def test_a_running_turn_waits_unless_the_session_is_over(tmp_path: Path) -> None:
    log = tmp_path / "S-1.jsonl"
    write_log(log, [*turn("one", "a", "ls"), user("two"), agent("half")])

    running = transcript.read(log, "S-1", 0, final=False)
    over = transcript.read(log, "S-1", 0, final=True)

    assert (running.turns, running.end) == (1, 5)
    assert (over.turns, over.end) == (2, 7) and "USER: two" in over.text


def test_the_cursor_skips_what_was_read(tmp_path: Path) -> None:
    log = tmp_path / "S-1.jsonl"
    write_log(log, turn("one", "a", "ls"))
    first = transcript.read(log, "S-1", 0, final=True)
    write_log(log, turn("two", "b", "pwd"), append=True)

    second = transcript.read(log, "S-1", first.end, final=True)

    assert "one" not in second.text and "USER: two" in second.text
    assert transcript.read(log, "S-1", second.end, final=True).turns == 0


def test_long_text_is_cut_and_the_cap_leaves_the_rest_for_next_time(tmp_path: Path) -> None:
    log = tmp_path / "S-1.jsonl"
    write_log(log, [*turn("q1", "x" * 5000, "ls"), *turn("q2", "y" * 5000, "ls")])

    excerpt = transcript.read(log, "S-1", 0, final=True, max_chars=3000)

    assert "…" in excerpt.text and "USER: q2" not in excerpt.text
    assert excerpt.more is True and excerpt.turns == 1
    rest = transcript.read(log, "S-1", excerpt.end, final=True, max_chars=3000)
    assert "USER: q2" in rest.text and rest.more is False


def test_channel_messages_are_the_task_of_a_worker(tmp_path: Path) -> None:
    log = tmp_path / "W-1.jsonl"
    channel = {"source": "acp", "type": "channel", "channel": {
        "kind": "message", "from": "S-0", "from_title": "orchestrator", "to": "W-1",
        "text": "implement the endpoint"}}  # fmt: skip
    write_log(log, [channel, agent("done"), turn_end()])

    excerpt = transcript.read(log, "W-1", 0, final=True)

    assert "[message from orchestrator] implement the endpoint" in excerpt.text


def test_a_missing_log_is_an_empty_excerpt(tmp_path: Path) -> None:
    assert transcript.read(tmp_path / "none.jsonl", "S", 3, final=True).turns == 0


def test_what_the_session_wrote_to_the_memory_is_collected_uncut(tmp_path: Path) -> None:
    log = tmp_path / "S-1.jsonl"
    long_line = "- " + "word " * 100 + "(log:2026-11-13)"
    shell = "chassis mem append a.md 'x y'"
    calls = [
        ("m", "mem_append", {"path": "a.md", "line": long_line}),
        ("s", "Run", {"command": shell}),
        ("r", "Read", {"path": "z.md"}),
    ]
    events = [acp("tool_call", toolCallId=i, title=t, rawInput=raw) for i, t, raw in calls]
    write_log(log, [user("save it"), *events, agent("saved"), turn_end()])

    excerpt = transcript.read(log, "S-1", 0, final=True)

    assert long_line in excerpt.written and shell in excerpt.written
    assert "z.md" not in excerpt.written
