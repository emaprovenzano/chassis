"""Translation of Claude stream-json lines into chassis events (ACP v1 payloads).

One test per row of the mapping table in demo-notes/specs/S-00036a.md section 2.
"""

from __future__ import annotations

import json
from typing import Any

from chassis.runs.schemas import ChassisEvent
from chassis.runs.translate_claude import MAX_TEXT, translate_line


def assistant_line(*blocks: dict[str, Any], parent: str | None = None) -> str:
    return json.dumps(
        {
            "type": "assistant",
            "message": {"role": "assistant", "content": list(blocks)},
            "parent_tool_use_id": parent,
            "timestamp": "2026-10-26T10:00:02.000Z",
        }
    )


def user_line(*blocks: dict[str, Any], parent: str | None = None) -> str:
    return json.dumps(
        {
            "type": "user",
            "message": {"role": "user", "content": list(blocks)},
            "parent_tool_use_id": parent,
        }
    )


def tool_use(tool_id: str, name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}


def tool_result(tool_id: str, text: str, *, error: bool = False) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": tool_id,
        "content": [{"type": "text", "text": text}],
        "is_error": error,
    }


def only(events: list[ChassisEvent]) -> ChassisEvent:
    assert len(events) == 1
    return events[0]


def text_of(event: ChassisEvent) -> str:
    assert event.update is not None
    content = event.update["content"]
    assert content["type"] == "text"
    return content["text"]


# -- envelope -----------------------------------------------------------


def test_envelope_keeps_seq_ts_source_and_parent() -> None:
    line = assistant_line({"type": "text", "text": "hi"}, parent="toolu_parent")

    event = only(translate_line(7, line))

    assert event.seq == 7
    assert event.ts == "2026-10-26T10:00:02.000Z"
    assert event.source == "claude"
    assert event.parent_tool_call_id == "toolu_parent"
    assert event.type == "update"
    assert event.truncated is False


def test_one_line_can_yield_several_events_with_the_same_seq() -> None:
    line = assistant_line(
        {"type": "text", "text": "Running the tests."},
        tool_use("toolu_01", "Bash", {"command": "pytest"}),
    )

    events = translate_line(7, line)

    assert [event.update["sessionUpdate"] for event in events if event.update] == [
        "agent_message_chunk",
        "tool_call",
    ]
    assert all(event.seq == 7 for event in events)


# -- mapping rows -------------------------------------------------------


def test_assistant_text_is_an_agent_message_chunk() -> None:
    event = only(translate_line(0, assistant_line({"type": "text", "text": "Running the tests."})))

    assert event.update is not None
    assert event.update["sessionUpdate"] == "agent_message_chunk"
    assert text_of(event) == "Running the tests."


def test_thinking_is_an_agent_thought_chunk() -> None:
    line = assistant_line({"type": "thinking", "thinking": "Let me look."})

    event = only(translate_line(0, line))

    assert event.update["sessionUpdate"] == "agent_thought_chunk"
    assert text_of(event) == "Let me look."


def test_redacted_thinking_is_an_empty_agent_thought_chunk() -> None:
    event = only(
        translate_line(0, assistant_line({"type": "redacted_thinking", "data": "encrypted"}))
    )

    assert event.update["sessionUpdate"] == "agent_thought_chunk"
    assert text_of(event) == ""


def test_tool_use_is_a_tool_call_with_kind_title_and_input() -> None:
    line = assistant_line(tool_use("toolu_01", "Bash", {"command": "uv run pytest -q"}))

    event = only(translate_line(3, line))

    update = event.update
    assert update is not None
    assert update["sessionUpdate"] == "tool_call"
    assert update["toolCallId"] == "toolu_01"
    assert update["name"] == "Bash"
    assert update["kind"] == "execute"
    assert update["status"] == "in_progress"
    assert update["title"] == "Run: uv run pytest -q"
    assert update["rawInput"] == {"command": "uv run pytest -q"}
    assert "content" not in update


def test_tool_kinds_follow_the_table() -> None:
    cases = {
        "Read": "read",
        "NotebookRead": "read",
        "Edit": "edit",
        "MultiEdit": "edit",
        "Write": "edit",
        "NotebookEdit": "edit",
        "Bash": "execute",
        "BashOutput": "execute",
        "Grep": "search",
        "Glob": "search",
        "LS": "search",
        "WebFetch": "fetch",
        "WebSearch": "fetch",
        "Task": "other",
        "mcp__x__y": "other",
    }
    for name, kind in cases.items():
        event = only(translate_line(0, assistant_line(tool_use("toolu_1", name, {}))))
        assert event.update is not None
        assert event.update["kind"] == kind, name


def test_read_has_a_path_location_and_a_title() -> None:
    event = only(
        translate_line(0, assistant_line(tool_use("toolu_1", "Read", {"file_path": "/w/a.md"})))
    )

    assert event.update["title"] == "Read /w/a.md"
    assert event.update["locations"] == [{"path": "/w/a.md"}]


def test_edit_carries_a_diff_and_a_location() -> None:
    event = only(
        translate_line(
            0,
            assistant_line(
                tool_use(
                    "toolu_1",
                    "Edit",
                    {"file_path": "/w/x.py", "old_string": "old", "new_string": "new"},
                )
            ),
        )
    )

    assert event.update["title"] == "Edit /w/x.py"
    assert event.update["locations"] == [{"path": "/w/x.py"}]
    assert event.update["content"] == [
        {"type": "diff", "path": "/w/x.py", "oldText": "old", "newText": "new"}
    ]


def test_multiedit_carries_one_diff_per_edit() -> None:
    event = only(
        translate_line(
            0,
            assistant_line(
                tool_use(
                    "toolu_1",
                    "MultiEdit",
                    {
                        "file_path": "/w/y.py",
                        "edits": [
                            {"old_string": "a", "new_string": "b"},
                            {"old_string": "c", "new_string": "d"},
                        ],
                    },
                )
            ),
        )
    )

    assert event.update["content"] == [
        {"type": "diff", "path": "/w/y.py", "oldText": "a", "newText": "b"},
        {"type": "diff", "path": "/w/y.py", "oldText": "c", "newText": "d"},
    ]


def test_write_is_a_diff_from_nothing() -> None:
    event = only(
        translate_line(
            0,
            assistant_line(
                tool_use("toolu_1", "Write", {"file_path": "/w/new.py", "content": "print('hi')\n"})
            ),
        )
    )

    assert event.update["content"] == [
        {"type": "diff", "path": "/w/new.py", "oldText": None, "newText": "print('hi')\n"}
    ]


def test_todowrite_is_a_plan_update() -> None:
    line = assistant_line(
        tool_use(
            "toolu_1",
            "TodoWrite",
            {
                "todos": [
                    {"content": "Read the spec", "status": "completed"},
                    {"content": "Write it", "status": "in_progress"},
                    {"content": "Check", "status": "pending"},
                    {"content": "Weird", "status": "cancelled"},
                ]
            },
        )
    )

    event = only(translate_line(0, line))

    assert event.update is not None
    assert event.update["sessionUpdate"] == "plan"
    assert event.update["entries"] == [
        {"content": "Read the spec", "priority": "medium", "status": "completed"},
        {"content": "Write it", "priority": "medium", "status": "in_progress"},
        {"content": "Check", "priority": "medium", "status": "pending"},
        {"content": "Weird", "priority": "medium", "status": "pending"},
    ]


def test_tool_result_is_a_completed_tool_call_update() -> None:
    event = only(translate_line(2, user_line(tool_result("toolu_01", "2 passed"))))

    assert event.update == {
        "sessionUpdate": "tool_call_update",
        "toolCallId": "toolu_01",
        "status": "completed",
        "content": [{"type": "content", "content": {"type": "text", "text": "2 passed"}}],
    }


def test_failed_tool_result_is_a_failed_update() -> None:
    event = only(translate_line(2, user_line(tool_result("toolu_01", "boom", error=True))))

    assert event.update["status"] == "failed"


def test_tool_result_images_become_a_placeholder() -> None:
    block = {
        "type": "tool_result",
        "tool_use_id": "toolu_01",
        "content": [
            {"type": "text", "text": "a"},
            {"type": "image", "source": {"type": "base64", "data": "AAAA"}},
        ],
    }

    event = only(translate_line(0, user_line(block)))

    assert event.update["content"][0]["content"]["text"] == "a\n[image]"


def test_user_text_is_a_user_message_chunk() -> None:
    event = only(translate_line(0, user_line({"type": "text", "text": "Please continue."})))

    assert event.update["sessionUpdate"] == "user_message_chunk"
    assert text_of(event) == "Please continue."


def test_system_init_becomes_an_init_event() -> None:
    event = only(
        translate_line(
            0,
            json.dumps(
                {
                    "type": "system",
                    "subtype": "init",
                    "model": "claude-sonnet-5-5",
                    "timestamp": "t",
                }
            ),
        )
    )

    assert event.type == "init"
    assert event.init == {"model": "claude-sonnet-5-5", "_meta": {"claude": {"subtype": "init"}}}
    assert event.ts == "t"


def test_permission_denied_is_a_failed_update_and_a_warning_notice() -> None:
    line = json.dumps(
        {
            "type": "system",
            "subtype": "permission_denied",
            "tool_name": "Bash",
            "tool_use_id": "toolu_01",
            "message": "denied by policy",
        }
    )

    events = translate_line(1, line)

    assert [event.update["sessionUpdate"] for event in events if event.update] == [
        "tool_call_update",
        "notice",
    ]
    assert events[0].update == {
        "sessionUpdate": "tool_call_update",
        "toolCallId": "toolu_01",
        "status": "failed",
    }
    assert events[1].update["severity"] == "warning"
    assert events[1].update["title"] == "denied by policy"
    assert events[1].update["_meta"]["claude"] == {
        "subtype": "permission_denied",
        "toolUseId": "toolu_01",
        "toolName": "Bash",
    }


def test_task_system_lines_become_info_notices() -> None:
    line = json.dumps(
        {
            "type": "system",
            "subtype": "task_started",
            "tool_use_id": "toolu_02",
            "description": "start server",
        }
    )

    event = only(translate_line(2, line))

    assert event.update["sessionUpdate"] == "notice"
    assert event.update["severity"] == "info"
    assert event.update["title"] == "start server"
    assert event.update["_meta"]["claude"] == {
        "subtype": "task_started",
        "toolUseId": "toolu_02",
    }


def test_result_is_turn_end_with_cost_and_turns() -> None:
    line = json.dumps(
        {
            "type": "result",
            "subtype": "success",
            "result": "done",
            "total_cost_usd": 0.5,
            "num_turns": 3,
        }
    )

    event = only(translate_line(9, line))

    assert event.type == "turn_end"
    assert event.turn == {
        "stopReason": "end_turn",
        "is_error": False,
        "text": "done",
        "_meta": {"claude": {"subtype": "success", "cost_usd": 0.5, "num_turns": 3}},
    }


def test_error_max_turns_stops_with_max_turn_requests() -> None:
    event = only(translate_line(0, json.dumps({"type": "result", "subtype": "error_max_turns"})))

    assert event.turn["stopReason"] == "max_turn_requests"
    assert event.turn["is_error"] is True


def test_max_token_results_stop_with_max_tokens() -> None:
    for subtype in ("error_max_tokens", "error_max_output_tokens"):
        event = only(translate_line(0, json.dumps({"type": "result", "subtype": subtype})))
        assert event.turn["stopReason"] == "max_tokens", subtype


def test_interrupted_result_stops_with_cancelled() -> None:
    event = only(translate_line(0, json.dumps({"type": "result", "subtype": "interrupted"})))

    assert event.turn["stopReason"] == "cancelled"
    assert event.turn["is_error"] is False


def test_approval_request_becomes_a_permission_request() -> None:
    line = json.dumps(
        {
            "type": "chassis",
            "subtype": "approval_request",
            "approval_id": "ap-1234",
            "tool_name": "Bash",
            "tool_use_id": "toolu_01",
            "input": {"command": "uv run pytest -q"},
        }
    )

    event = only(translate_line(3, line))

    assert event.type == "permission_request"
    assert event.permission is not None
    assert event.permission["approval_id"] == "ap-1234"
    tool_call = event.permission["toolCall"]
    assert tool_call["toolCallId"] == "toolu_01"
    assert tool_call["name"] == "Bash"
    assert tool_call["kind"] == "execute"
    assert tool_call["status"] == "pending"
    assert tool_call["title"] == "Run: uv run pytest -q"
    assert tool_call["rawInput"] == {"command": "uv run pytest -q"}
    assert [option["kind"] for option in event.permission["options"]] == [
        "allow_once",
        "reject_once",
        "allow_always",
    ]
    assert [option["optionId"] for option in event.permission["options"]] == [
        "allow",
        "deny",
        "allow_always",
    ]


def test_approval_request_carries_the_edit_diff() -> None:
    line = json.dumps(
        {
            "type": "chassis",
            "subtype": "approval_request",
            "approval_id": "ap-1",
            "tool_name": "Edit",
            "tool_use_id": "toolu_1",
            "input": {"file_path": "/w/x.py", "old_string": "a", "new_string": "b"},
        }
    )

    event = only(translate_line(0, line))

    assert event.permission["toolCall"]["content"] == [
        {"type": "diff", "path": "/w/x.py", "oldText": "a", "newText": "b"}
    ]


def test_approval_resolution_selects_the_option() -> None:
    line = json.dumps(
        {
            "type": "chassis",
            "subtype": "approval_resolved",
            "approval_id": "ap-1234",
            "decision": "allow_always",
        }
    )

    event = only(translate_line(4, line))

    assert event.type == "permission_resolved"
    assert event.permission == {
        "approval_id": "ap-1234",
        "outcome": {"outcome": "selected", "optionId": "allow_always"},
    }


def test_unknown_approval_decision_is_cancelled() -> None:
    line = json.dumps(
        {"type": "chassis", "subtype": "approval_resolved", "approval_id": "ap-1", "decision": "?"}
    )

    event = only(translate_line(0, line))

    assert event.permission["outcome"] == {"outcome": "cancelled"}


# -- robustness, truncation, ignored lines ------------------------------


def test_malformed_line_never_raises() -> None:
    event = only(translate_line(3, '{"type": "assistant", "message": '))

    assert event.update["sessionUpdate"] == "notice"
    assert event.update["severity"] == "warning"
    assert event.update["title"] == "unparseable line"
    assert event.seq == 3


def test_non_object_json_is_unparseable() -> None:
    event = only(translate_line(0, "[1, 2, 3]"))

    assert event.update["title"] == "unparseable line"


def test_blank_line_is_ignored() -> None:
    assert translate_line(0, "  \n") == []


def test_ignored_system_and_unknown_lines_produce_nothing() -> None:
    for line in (
        json.dumps({"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 9}),
        json.dumps({"type": "system", "subtype": "hook_started"}),
        json.dumps({"type": "system", "subtype": "background_tasks_changed"}),
        json.dumps({"type": "rate_limit_event"}),
        json.dumps({"type": "tool_progress"}),
        json.dumps({"type": "chassis", "subtype": "something_else"}),
    ):
        assert translate_line(0, line) == [], line


def test_long_text_is_truncated_and_flagged() -> None:
    line = assistant_line({"type": "text", "text": "x" * (MAX_TEXT + 50)})

    event = only(translate_line(0, line))

    assert len(text_of(event)) == MAX_TEXT
    assert event.truncated is True


def test_short_text_is_not_flagged() -> None:
    event = only(translate_line(0, assistant_line({"type": "text", "text": "short"})))

    assert event.truncated is False


def test_long_result_text_is_truncated_too() -> None:
    line = json.dumps({"type": "result", "subtype": "success", "result": "y" * (MAX_TEXT + 1)})

    event = only(translate_line(0, line))

    assert len(event.turn["text"]) == MAX_TEXT
    assert event.truncated is True


def test_tool_use_without_an_id_is_a_warning_notice() -> None:
    block = {"type": "tool_use", "name": "Read", "input": {"file_path": "/w/a.md"}}

    event = only(translate_line(0, assistant_line(block)))

    assert event.update["sessionUpdate"] == "notice"
    assert event.update["severity"] == "warning"
    assert event.update["title"] == "tool call without an id"
    assert event.update["_meta"]["claude"] == {"toolName": "Read"}


def test_tool_result_without_an_id_is_a_warning_notice() -> None:
    block = {"type": "tool_result", "content": "orphan"}

    event = only(translate_line(0, user_line(block)))

    assert event.update["title"] == "tool result without an id"
