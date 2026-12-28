"""The tail of a run's log: what the run row shows as "now", its cost and its context.

Claude lines keep a minimal raw reader (it needs scalars, runs for every listing and does not
build events). ACP envelope lines get the same treatment: "now" is the last tool call still open,
cost and context come from the last ``usage_update``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.coerce import as_float, as_str

TAIL_BYTES = 64 * 1024
NOW_MAX_CHARS = 200
#: now text, cost, turns, context tokens, context window
TailState = tuple[str | None, float | None, int | None, int | None, int | None]


def read_tail(path: Path, size: int) -> bytes:
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        end = handle.tell()
        start = max(0, end - size)
        handle.seek(start)
        data = handle.read()
    if start > 0:
        newline = data.find(b"\n")
        return data[newline + 1 :] if newline >= 0 else b""
    return data


def _in_progress_todo(tool_input: dict[str, Any]) -> str | None:
    """The plan item being worked on, from a TodoWrite call."""
    todos = tool_input.get("todos")
    if not isinstance(todos, list):
        return None
    for item in todos:
        if isinstance(item, dict) and item.get("status") == "in_progress":
            text = item.get("activeForm") or item.get("content")
            if isinstance(text, str) and text.strip():
                return text
    return None


def summarize_tool_use(tool_name: str | None, tool_input: dict[str, Any] | None) -> str | None:
    """Short one-line description of a tool call: ``Bash: uv run pytest -q``, never raw JSON.

    A TodoWrite shows the item in progress; a tool without a path, command or pattern shows only
    its name.
    """
    detail = ""
    if isinstance(tool_input, dict):
        if tool_name == "TodoWrite":
            return _clip(_in_progress_todo(tool_input) or tool_name)
        for key in ("command", "file_path", "pattern", "path", "description", "url"):
            value = tool_input.get(key)
            if isinstance(value, str) and value:
                detail = value
                break
    text = f"{tool_name}: {detail}" if tool_name and detail else (tool_name or detail)
    return _clip(text)


def _clip(text: str | None) -> str | None:
    if not text:
        return None
    text = " ".join(text.split())
    return text[:NOW_MAX_CHARS] if text else None


def _acp_call_text(update: dict[str, Any]) -> str | None:
    """What an ACP tool call is doing, for the run row's "now"."""
    title = as_str(update.get("title")) or None
    name = as_str(update.get("name")) or None
    text = title or name
    return " ".join(text.split())[:NOW_MAX_CHARS] if text else None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


@dataclass
class _Scan:
    """What the lines read so far say; the last one wins."""

    now: str | None = None
    cost_usd: float | None = None
    num_turns: int | None = None
    context_tokens: int | None = None
    context_window: int | None = None
    open_call: str | None = None

    def state(self) -> TailState:
        return self.now, self.cost_usd, self.num_turns, self.context_tokens, self.context_window

    def feed(self, payload: dict[str, Any]) -> None:
        if payload.get("source") == "acp":
            self._acp(payload)
        elif payload.get("type") == "assistant":
            self._assistant(payload)
        elif payload.get("type") == "result":
            self.cost_usd = as_float(payload.get("total_cost_usd"))
            self.num_turns = _as_int(payload.get("num_turns"))

    def _assistant(self, payload: dict[str, Any]) -> None:
        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            self.now = summarize_tool_use(
                block.get("name") if isinstance(block.get("name"), str) else None,
                block.get("input") if isinstance(block.get("input"), dict) else None,
            )

    def _acp(self, payload: dict[str, Any]) -> None:
        event_type = payload.get("type")
        if event_type == "turn_end":
            self.open_call = self.now = None
            return
        update = payload.get("update") if event_type == "update" else None
        if not isinstance(update, dict):
            return
        kind = update.get("sessionUpdate")
        if kind == "tool_call":
            self.open_call = as_str(update.get("toolCallId")) or None
            self.now = _acp_call_text(update)
        elif kind == "tool_call_update":
            done = update.get("status") in ("completed", "failed")
            if done and update.get("toolCallId") == self.open_call:
                self.open_call = self.now = None
        elif kind == "usage_update":
            self._usage(update)

    def _usage(self, update: dict[str, Any]) -> None:
        cost = update.get("cost")
        amount = as_float(cost.get("amount") if isinstance(cost, dict) else None)
        if amount is not None:
            self.cost_usd = amount
        if _as_int(update.get("used")) is not None:
            self.context_tokens = _as_int(update.get("used"))
        if _as_int(update.get("size")) is not None:
            self.context_window = _as_int(update.get("size"))


def scan(path: Path) -> TailState:
    """Scan only the tail of the log at *path* for the last tool call and the usage numbers."""
    try:
        data = read_tail(path, TAIL_BYTES)
    except (ValueError, OSError):
        return None, None, None, None, None
    found = _Scan()
    for raw in data.splitlines():
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw.decode("utf-8", errors="replace"))
        except (ValueError, RecursionError):
            continue
        if isinstance(payload, dict):
            found.feed(payload)
    return found.state()
