"""One chassis view for every agent's tool calls.

The lines come from real runs of the three agents (`tests/fixtures/agents/README.md`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from chassis.runs.logline import read_line
from chassis.runs.schemas import ChassisEvent
from chassis.runs.tool_view import ToolViews, tool_view

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "agents"


def payloads(name: str) -> list[dict[str, Any]]:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def annotate(name: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    views = ToolViews()
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for payload in payloads(name):
        view = views.annotate(payload)
        if view is not None:
            found.append((payload["update"], view))
    return found


def events_of(name: str) -> list[ChassisEvent]:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return [event for seq, line in enumerate(text.splitlines()) for event in read_line(seq, line)]


@pytest.mark.parametrize(
    "name",
    [
        "claude-subagents.jsonl",
        "codex-subagents.jsonl",
        "opencode-subagents.jsonl",
        "codex-mcp.jsonl",
    ],
)
def test_a_row_header_and_its_summary_never_hold_raw_json(name: str) -> None:
    annotated = annotate(name)
    assert annotated
    for _, view in annotated:
        assert '{"' not in view["label"]
        assert '{"' not in view["summary"]
        assert view["type"] in {
            "subagent",
            "command",
            "read",
            "edit",
            "search",
            "fetch",
            "think",
            "other",
        }


def test_claude_subagents_and_the_calls_they_made() -> None:
    views = {update["toolCallId"]: view for update, view in annotate("claude-subagents.jsonl")}

    first = views["toolu_01L6sXLFCLj1xcGsZohS9zyo"]
    assert first["type"] == "subagent"
    assert first["label"] == "Agent"
    assert first["summary"] == "description: List src/main files"
    assert first["parent_id"] is None

    # A Bash call the subagent made carries the Agent call it belongs to.
    nested = views["toolu_0187ZgCDcagxtZh5LvnSDbYf"]
    assert nested["type"] == "command"
    assert nested["summary"] == "command: find src/main -type f | sort"
    assert nested["parent_id"] == "toolu_01L6sXLFCLj1xcGsZohS9zyo"


def test_codex_subagent_calls_are_subagents() -> None:
    for update, view in annotate("codex-subagents.jsonl"):
        assert view["type"] == "subagent", update.get("title")
        assert view["label"] in ("spawnAgent", "wait")
    spawned = [v for _, v in annotate("codex-subagents.jsonl") if v["label"] == "spawnAgent"]
    assert spawned[0]["summary"].startswith("prompt: Elenca tutti i file sotto src/test")


def test_opencode_subagents_nest_the_calls_of_their_child_session() -> None:
    views = {update["toolCallId"]: view for update, view in annotate("opencode-subagents.jsonl")}

    parent = views["call_77b0dcb21ee44efd813937a9"]
    assert parent["type"] == "subagent"
    assert parent["label"] == "explore"
    assert parent["summary"] == "description: Elenca file src/main"
    assert parent["parent_id"] is None

    child = views["ses_dc266e9ceffdqctVBRJfMG1ICh:call_cc1a4ca140784876ae73cbf4"]
    assert child["type"] == "command"
    assert child["parent_id"] == "call_77b0dcb21ee44efd813937a9"


def test_a_codex_mcp_call_names_its_server_and_tool_and_quotes_one_argument() -> None:
    """The line comes from S-20261204-113059-6e4a."""
    lines = [
        view
        for update, view in annotate("codex-mcp.jsonl")
        if update["toolCallId"] == "exec-90958063-28b6-4e3a-90b3-ab80f0bb8bae"
    ]

    assert lines
    for call in lines:
        assert call["type"] == "other"
        assert call["label"] == "chassis · mem_read"
        assert call["summary"] == "path: context/conventions.md"
        assert "{" not in call["summary"]


def test_an_mcp_call_with_capitalised_field_names_is_the_same_row() -> None:
    view = tool_view(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "c1",
            "name": "call_mcp_tool",
            "kind": "execute",
            "rawInput": {
                "ServerName": "chassis",
                "ToolName": "send_message",
                "Arguments": {"to": "x", "text": "hi"},
            },
        }
    )

    assert view is not None
    assert view["type"] == "other"
    assert view["label"] == "chassis · send_message"


def test_capitalised_fields_without_call_mcp_tool_are_not_an_mcp_call() -> None:
    view = tool_view(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "c1",
            "kind": "execute",
            "rawInput": {
                "ServerName": "chassis",
                "ToolName": "send_message",
                "Arguments": {"to": "x", "text": "hi"},
            },
        }
    )

    assert view is not None
    assert view["label"] != "chassis · send_message"


def test_a_codex_later_update_keeps_the_mcp_label_from_the_previous_view() -> None:
    views = ToolViews()
    first = views.annotate(
        {
            "type": "update",
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "c1",
                "title": "mcp.srv.tool",
                "kind": "execute",
                "rawInput": {"server": "srv", "tool": "tool", "arguments": {"a": "x"}},
                "_meta": {"is_mcp_tool_call": True},
            },
        }
    )
    assert first is not None and first["label"] == "srv · tool"
    later = views.annotate(
        {
            "type": "update",
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "c1",
                "rawInput": {"server": "srv", "tool": "tool", "arguments": {}},
            },
        }
    )
    assert later is not None
    assert later["label"] == "srv · tool"


def test_a_command_line_field_is_the_command_of_the_row() -> None:
    view = tool_view(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "c2",
            "kind": "execute",
            "rawInput": {"CommandLine": "ls -la", "WaitMsBeforeAsync": 0},
        }
    )

    assert view is not None
    assert view["type"] == "command"
    assert view["summary"] == "CommandLine: ls -la"


def test_a_guardian_review_is_not_a_row_but_the_state_of_the_call_it_reviews() -> None:
    views = {update["toolCallId"]: view for update, view in annotate("codex-mcp.jsonl")}

    review = views["guardian_assessment:c963c179-355a-4401-b031-c70c3a4adea0"]
    assert review["hidden"] is True
    assert review["review_target"] == "exec-90958063-28b6-4e3a-90b3-ab80f0bb8bae"
    assert review["review_status"] == "approved"


def test_the_view_is_stored_on_the_log_line_and_read_back_from_it() -> None:
    """A line written by a session carries its view; a reader of an older log computes it."""
    stored = {
        "source": "acp",
        "type": "update",
        "update": {
            "sessionUpdate": "tool_call",
            "toolCallId": "c1",
            "title": "weird_tool",
            "kind": "other",
            "rawInput": {"prompt": "do it"},
        },
    }
    fresh = ToolViews().annotate(stored)
    assert fresh == {
        "type": "other",
        "label": "weird_tool",
        "summary": "prompt: do it",
        "parent_id": None,
    }
    line = json.dumps({**stored, "tool_view": fresh})
    (event,) = read_line(0, line)
    assert event.tool_view == fresh

    # An older log without the view: the line alone still says what the call was.
    older = read_line(0, json.dumps(stored))
    assert older[0].tool_view == fresh


def test_an_unknown_tool_quotes_its_input_fields_not_its_json() -> None:
    view = tool_view(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "x",
            "title": "",
            "kind": "other",
            "rawInput": {"query": "find me", "limit": 10},
        }
    )
    assert view is not None
    assert view["type"] == "other"
    assert view["summary"] == "query: find me"


def test_a_later_update_keeps_what_the_first_line_said() -> None:
    """Agents send the title and the tool once; the completion only carries a status."""
    views = ToolViews()
    first = views.annotate(
        {
            "type": "update",
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "c1",
                "title": "spawnAgent",
                "kind": "other",
                "rawInput": {"prompt": "list the files"},
            },
        }
    )
    assert first is not None
    later = views.annotate(
        {
            "type": "update",
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "c1",
                "status": "completed",
            },
        }
    )
    assert later == first


def test_every_tool_event_of_the_three_logs_has_a_view() -> None:
    for name in (
        "claude-subagents.jsonl",
        "codex-subagents.jsonl",
        "opencode-subagents.jsonl",
        "codex-mcp.jsonl",
    ):
        for event in events_of(name):
            update = event.update or {}
            if update.get("sessionUpdate") in ("tool_call", "tool_call_update"):
                assert event.tool_view is not None, (name, event.seq)
