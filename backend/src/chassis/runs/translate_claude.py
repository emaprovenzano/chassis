"""Translate Claude Code stream-json lines into chassis events (ACP v1 payloads).

One input line yields zero or more :class:`ChassisEvent` objects; the function never raises (a
malformed line becomes a warning notice). Logs on disk stay Claude stream-json: the translation
happens when events are read (follow stream, history, external sessions). The ACP payloads are
kept as JSON dicts with the protocol's own names and are validated against the pinned v1 schema
in the tests.
"""

from __future__ import annotations

import json
from typing import Any

from ..core.coerce import as_float, as_str
from .schemas import ChassisEvent
from .tool_view import (
    as_text,
    content_text,
    plan_entries,
    tool_content,
    tool_kind,
    tool_locations,
    tool_title,
)

MAX_TEXT = 4000
TASK_PREFIX = "task_"
APPROVAL_OPTIONS: tuple[dict[str, str], ...] = (
    {"optionId": "allow", "name": "Approve", "kind": "allow_once"},
    {"optionId": "deny", "name": "Deny", "kind": "reject_once"},
    {"optionId": "allow_always", "name": "Always allow for this session", "kind": "allow_always"},
)
STOP_REASONS: dict[str, str] = {
    "success": "end_turn",
    "error_max_turns": "max_turn_requests",
    "error_max_tokens": "max_tokens",
    "error_max_output_tokens": "max_tokens",
    "interrupted": "cancelled",
    "cancelled": "cancelled",
    "aborted": "cancelled",
}
DECISIONS = frozenset({"allow", "deny", "allow_always"})


def translate_line(seq: int, line: str | bytes) -> list[ChassisEvent]:
    """Translate one jsonl line into zero or more events.

    ``seq`` is the zero-based line index in the log. Malformed input never raises: it yields a
    warning ``notice`` update.
    """
    if isinstance(line, bytes):
        line = line.decode("utf-8", errors="replace")
    if not line.strip():
        return []
    try:
        payload = json.loads(line)
    except (ValueError, RecursionError):
        return [_unparseable(seq)]
    if not isinstance(payload, dict):
        return [_unparseable(seq)]

    line_type = payload.get("type")
    if line_type == "assistant":
        return _assistant(seq, payload)
    if line_type == "user":
        return _user(seq, payload)
    if line_type == "system":
        return _system(seq, payload)
    if line_type == "result":
        return [_result(seq, payload)]
    if line_type == "chassis":
        return _chassis(seq, payload)
    # rate_limit_event, tool_progress, thinking_tokens, hooks, vcs state, ... : ignored as before.
    return []


# -- envelope helpers ---------------------------------------------------


def _event(
    seq: int,
    payload: dict[str, Any],
    event_type: str,
    *,
    update: dict[str, Any] | None = None,
    permission: dict[str, Any] | None = None,
    turn: dict[str, Any] | None = None,
    init: dict[str, Any] | None = None,
    truncated: bool = False,
) -> ChassisEvent:
    return ChassisEvent(
        seq=seq,
        ts=as_str(payload.get("timestamp")),
        source="claude",
        parent_tool_call_id=as_str(payload.get("parent_tool_use_id")),
        truncated=truncated,
        type=event_type,
        update=update,
        permission=permission,
        turn=turn,
        init=init,
    )


def _update(
    seq: int,
    payload: dict[str, Any],
    update: dict[str, Any],
    *,
    truncated: bool = False,
) -> ChassisEvent:
    return _event(seq, payload, "update", update=update, truncated=truncated)


def _unparseable(seq: int) -> ChassisEvent:
    return _update(
        seq,
        {},
        {
            "sessionUpdate": "notice",
            "severity": "warning",
            "title": "unparseable line",
            "_meta": {"claude": {"subtype": "unparseable"}},
        },
    )


def _text_chunk(session_update: str, text: str) -> dict[str, Any]:
    return {"sessionUpdate": session_update, "content": {"type": "text", "text": text}}


def _truncate(text: str | None) -> tuple[str | None, bool]:
    if text is None:
        return None, False
    if len(text) > MAX_TEXT:
        return text[:MAX_TEXT], True
    return text, False


# -- Claude line types --------------------------------------------------


def _assistant(seq: int, payload: dict[str, Any]) -> list[ChassisEvent]:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return []

    events: list[ChassisEvent] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text, truncated = _truncate(as_text(block.get("text")))
            events.append(
                _update(
                    seq,
                    payload,
                    _text_chunk("agent_message_chunk", text or ""),
                    truncated=truncated,
                )
            )
        elif block_type == "thinking":
            text, truncated = _truncate(as_text(block.get("thinking")))
            events.append(
                _update(
                    seq,
                    payload,
                    _text_chunk("agent_thought_chunk", text or ""),
                    truncated=truncated,
                )
            )
        elif block_type == "redacted_thinking":
            events.append(_update(seq, payload, _text_chunk("agent_thought_chunk", "")))
        elif block_type == "tool_use":
            name = as_str(block.get("name"))
            tool_input = block.get("input")
            if name == "TodoWrite":
                events.append(
                    _update(
                        seq,
                        payload,
                        {"sessionUpdate": "plan", "entries": plan_entries(tool_input)},
                    )
                )
                continue
            tool_id = as_str(block.get("id"))
            if tool_id is None:
                events.append(
                    _notice(
                        seq,
                        payload,
                        "warning",
                        "tool call without an id",
                        {"toolName": name},
                    )
                )
                continue
            call = _tool_call(tool_id, name, tool_input, "in_progress")
            events.append(_update(seq, payload, {"sessionUpdate": "tool_call", **call}))
    return events


def _user(seq: int, payload: dict[str, Any]) -> list[ChassisEvent]:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        text, truncated = _truncate(content)
        return [
            _update(
                seq,
                payload,
                _text_chunk("user_message_chunk", text or ""),
                truncated=truncated,
            )
        ]
    if not isinstance(content, list):
        return []

    events: list[ChassisEvent] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "tool_result":
            tool_id = as_str(block.get("tool_use_id"))
            if tool_id is None:
                events.append(_notice(seq, payload, "warning", "tool result without an id", None))
                continue
            text, truncated = _truncate(content_text(block.get("content")))
            status = "failed" if _error_flag(block.get("is_error")) else "completed"
            events.append(
                _update(
                    seq,
                    payload,
                    {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": tool_id,
                        "status": status,
                        "content": [
                            {"type": "content", "content": {"type": "text", "text": text or ""}}
                        ],
                    },
                    truncated=truncated,
                )
            )
        elif block_type == "text":
            text, truncated = _truncate(as_text(block.get("text")))
            events.append(
                _update(
                    seq,
                    payload,
                    _text_chunk("user_message_chunk", text or ""),
                    truncated=truncated,
                )
            )
    return events


def _system(seq: int, payload: dict[str, Any]) -> list[ChassisEvent]:
    subtype = payload.get("subtype")
    if subtype == "init":
        return [
            _event(
                seq,
                payload,
                "init",
                init={
                    "model": as_str(payload.get("model")),
                    "_meta": {"claude": {"subtype": "init"}},
                },
            )
        ]
    if subtype == "permission_denied":
        text, truncated = _truncate(
            as_text(payload.get("message")) or as_text(payload.get("decision_reason"))
        )
        title = text or "permission denied"
        events: list[ChassisEvent] = []
        tool_id = as_str(payload.get("tool_use_id"))
        if tool_id is not None:
            events.append(
                _update(
                    seq,
                    payload,
                    {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": tool_id,
                        "status": "failed",
                    },
                )
            )
        events.append(
            _notice(
                seq,
                payload,
                "warning",
                title,
                {
                    "subtype": "permission_denied",
                    "toolUseId": tool_id,
                    "toolName": as_str(payload.get("tool_name")),
                },
                truncated=truncated,
            )
        )
        return events
    if isinstance(subtype, str) and subtype.startswith(TASK_PREFIX):
        text, truncated = _truncate(_task_text(payload))
        return [
            _notice(
                seq,
                payload,
                "info",
                text or subtype,
                {"subtype": subtype, "toolUseId": as_str(payload.get("tool_use_id"))},
                truncated=truncated,
            )
        ]
    return []


def _result(seq: int, payload: dict[str, Any]) -> ChassisEvent:
    subtype = payload.get("subtype")
    is_error = bool(payload.get("is_error")) or (
        isinstance(subtype, str) and subtype.startswith("error")
    )
    stop_reason = STOP_REASONS.get(subtype if isinstance(subtype, str) else "", "end_turn")
    text, truncated = _truncate(as_text(payload.get("result")))
    turn: dict[str, Any] = {
        "stopReason": stop_reason,
        "is_error": is_error,
        "text": text,
    }
    meta: dict[str, Any] = {}
    if isinstance(subtype, str):
        meta["subtype"] = subtype
    cost = as_float(payload.get("total_cost_usd"))
    if cost is not None:
        meta["cost_usd"] = cost
    turns = _as_int(payload.get("num_turns"))
    if turns is not None:
        meta["num_turns"] = turns
    if meta:
        turn["_meta"] = {"claude": meta}
    return _event(seq, payload, "turn_end", turn=turn, truncated=truncated)


def _chassis(seq: int, payload: dict[str, Any]) -> list[ChassisEvent]:
    subtype = payload.get("subtype")
    approval_id = as_str(payload.get("approval_id"))
    if subtype == "approval_request":
        if approval_id is None:
            return [_notice(seq, payload, "warning", "approval request without an id", None)]
        tool_name = as_str(payload.get("tool_name"))
        tool_input = payload.get("input")
        tool_id = as_str(payload.get("tool_use_id")) or approval_id
        return [
            _event(
                seq,
                payload,
                "permission_request",
                permission={
                    "approval_id": approval_id,
                    "toolCall": _tool_call(tool_id, tool_name, tool_input, "pending"),
                    "options": [dict(option) for option in APPROVAL_OPTIONS],
                },
            )
        ]
    if subtype == "approval_resolved":
        if approval_id is None:
            return [_notice(seq, payload, "warning", "approval resolution without an id", None)]
        decision = as_str(payload.get("decision"))
        outcome: dict[str, str] = (
            {"outcome": "selected", "optionId": decision}
            if decision in DECISIONS
            else {"outcome": "cancelled"}
        )
        return [
            _event(
                seq,
                payload,
                "permission_resolved",
                permission={"approval_id": approval_id, "outcome": outcome},
            )
        ]
    return []


# -- ACP payload pieces -------------------------------------------------


def _tool_call(tool_id: str, name: str | None, tool_input: Any, status: str) -> dict[str, Any]:
    """A ``ToolCall`` (or the ``ToolCallUpdate`` of a permission request) for one Claude tool."""
    call: dict[str, Any] = {
        "toolCallId": tool_id,
        "title": tool_title(name, tool_input),
        "kind": tool_kind(name),
        "status": status,
    }
    if name is not None:
        call["name"] = name
    if tool_input is not None:
        call["rawInput"] = tool_input
    locations = tool_locations(tool_input)
    if locations:
        call["locations"] = locations
    content = tool_content(name, tool_input)
    if content:
        call["content"] = content
    return call


def _notice(
    seq: int,
    payload: dict[str, Any],
    severity: str,
    title: str,
    claude: dict[str, Any] | None,
    *,
    truncated: bool = False,
) -> ChassisEvent:
    update: dict[str, Any] = {
        "sessionUpdate": "notice",
        "severity": severity,
        "title": title or "notice",
    }
    if claude is not None:
        update["_meta"] = {"claude": claude}
    return _update(seq, payload, update, truncated=truncated)


# -- small helpers -------------------------------------------------------


def _task_text(payload: dict[str, Any]) -> str | None:
    for key in ("description", "message", "summary"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    patch = payload.get("patch")
    if isinstance(patch, dict):
        status = patch.get("status")
        if isinstance(status, str) and status:
            return f"status={status}"
    return None


def _error_flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _as_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
