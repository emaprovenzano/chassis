"""Golden test: every Claude line type in one synthetic log.

The fixture is written by hand (no real user content); the expected file freezes the translated
ChassisEvent list, so a change in the mapping must be visible in the diff.
"""

from __future__ import annotations

import json
from pathlib import Path

from chassis.runs.translate_claude import translate_line

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "claude"
LOG = FIXTURES / "every_line.jsonl"
EXPECTED = FIXTURES / "every_line.expected.json"


def translate_file(path: Path) -> list[dict]:
    events: list[dict] = []
    for seq, line in enumerate(path.read_text(encoding="utf-8").splitlines(keepends=True)):
        events.extend(event.model_dump(mode="json") for event in translate_line(seq, line))
    return events


def test_every_line_type_translates_as_frozen() -> None:
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))

    assert translate_file(LOG) == expected


def test_the_fixture_covers_every_line_type() -> None:
    events = translate_file(LOG)

    updates = {event["update"]["sessionUpdate"] for event in events if event["type"] == "update"}
    assert {
        "user_message_chunk",
        "agent_message_chunk",
        "agent_thought_chunk",
        "tool_call",
        "tool_call_update",
        "plan",
        "notice",
    } <= updates
    assert {event["type"] for event in events} == {
        "update",
        "permission_request",
        "permission_resolved",
        "turn_end",
        "init",
    }
