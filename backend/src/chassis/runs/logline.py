"""Read one run-log line as chassis events.

A line that is already a ``ChassisEvent`` envelope (``source: "acp"``) is taken as it is: a real
ACP agent's frames are logged verbatim, so nothing is translated. Every other line is a native
Claude stream-json line and goes through :func:`translate_line`. This is the single entry point
of the follow stream, the history readers and the external sessions.
"""

from __future__ import annotations

import json
from typing import Any

from ..core.coerce import as_str
from .schemas import ChassisEvent
from .tool_view import ToolViews, tool_view
from .translate_claude import translate_line

EVENT_TYPES = frozenset(
    {
        "update",
        "permission_request",
        "permission_resolved",
        "turn_end",
        "init",
        "channel",
    }
)


def read_line(seq: int, line: str | bytes, views: ToolViews | None = None) -> list[ChassisEvent]:
    """Events of one log line; ``seq`` is the line index in the log.

    *views* follows one run across the lines of a file: an old log carries no stored view, and a
    line on its own cannot say which subagent a child call belongs to.
    """
    if isinstance(line, bytes):
        line = line.decode("utf-8", errors="replace")
    if not line.strip():
        return []
    payload = _json(line)
    if isinstance(payload, dict) and payload.get("source") == "acp":
        return [_acp_event(seq, payload, views)]
    return translate_line(seq, line)


def _acp_event(seq: int, payload: dict[str, Any], views: ToolViews | None = None) -> ChassisEvent:
    event_type = payload.get("type")
    if event_type not in EVENT_TYPES:
        return _unparseable(seq)
    update = _dict(payload.get("update"))
    try:
        return ChassisEvent(
            seq=seq,
            ts=as_str(payload.get("ts")),
            source="acp",
            parent_tool_call_id=None,
            truncated=bool(payload.get("truncated")),
            type=event_type,
            update=update,
            tool_view=_view_of(payload, update, views),
            permission=_dict(payload.get("permission")),
            turn=_dict(payload.get("turn")),
            init=_dict(payload.get("init")),
            channel=_dict(payload.get("channel")),
        )
    except ValueError:
        return _unparseable(seq)


def _view_of(
    payload: dict[str, Any], update: dict[str, Any] | None, views: ToolViews | None
) -> dict[str, Any] | None:
    """The stored view of a tool call, the run's when a reader keeps one, else its own line's."""
    stored = _dict(payload.get("tool_view"))
    if stored is not None:
        return stored
    if views is not None:
        return views.annotate(payload)
    return tool_view(update) if update is not None else None


def _unparseable(seq: int) -> ChassisEvent:
    return ChassisEvent(
        seq=seq,
        source="acp",
        type="update",
        update={
            "sessionUpdate": "notice",
            "severity": "warning",
            "title": "unparseable line",
            "_meta": {"acp": {"invalid": True}},
        },
    )


def _json(line: str) -> Any:
    try:
        return json.loads(line)
    except (ValueError, RecursionError):
        return None


def _dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None
