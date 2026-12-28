"""Reading a Claude Code transcript: the session id, the file state and the line parser."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Any

from ..runs.insight import SUBAGENT_TOOLS, LogInsight
from ..runs.logline import read_line
from ..runs.registry import (
    EXTERNAL_PREFIX,
)
from ..runs.schemas import ChassisEvent
from ..runs.tail import summarize_tool_use

RUNNING_WINDOW_S = 120.0
TITLE_MAX_CHARS = 80
WORKER_INIT_SCAN_LINES = 50
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
TITLE_KEYS = ("aiTitle", "title", "content")

#: Lines of a transcript searched for the folder it started in.
CWD_SCAN_LINES = 50

WindowResolver = Callable[[str, str], int]


def external_run_id(session_id: str) -> str:
    return f"{EXTERNAL_PREFIX}{session_id}"


def guess_connection(model: str) -> str:
    lowered = model.lower()
    if lowered.startswith("claude"):
        return "claude-pro"
    if lowered.startswith("deepseek"):
        return "deepseek"
    return "unknown"


def encode_root(root: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(root))


def same_project(cwd: str, root: Path) -> bool:
    """Whether a session that started in *cwd* is one of the project at *root*."""
    try:
        return Path(cwd).expanduser().resolve().is_relative_to(Path(root).resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def first_cwd(path: Path) -> str | None:
    """The folder a transcript says it started in, from its first lines."""
    try:
        with path.open("rb") as handle:
            for raw in islice(handle, CWD_SCAN_LINES):
                try:
                    payload = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                cwd = payload.get("cwd") if isinstance(payload, dict) else None
                if isinstance(cwd, str) and cwd:
                    return cwd
    except OSError:
        pass
    return None


def belongs_to(folder: Path, root: Path) -> bool:
    """Whether Claude Code's *folder* is the one of *root*: several paths encode to one name.

    ``False`` only when its transcripts name other folders and never this one.
    """
    found = [cwd for path in sorted(folder.glob("*.jsonl")) if (cwd := first_cwd(path))]
    return not found or any(same_project(cwd, root) for cwd in found)


@dataclass
class FileState:
    """Facts derived from one transcript, advanced by reading appended bytes only."""

    offset: int = 0
    lines: int = 0
    title: str | None = None
    first_user_text: str | None = None
    model: str | None = None
    started_at: str | None = None
    now: str | None = None
    #: The assistant has answered at least once, so a pause in the session means "your turn".
    answered: bool = False
    #: The folder the session started in.
    cwd: str | None = None
    insight: LogInsight = field(default_factory=LogInsight)

    def feed(self, seq: int, payload: dict[str, Any]) -> None:
        timestamp = payload.get("timestamp")
        if self.started_at is None and isinstance(timestamp, str):
            self.started_at = timestamp
        cwd = payload.get("cwd")
        if self.cwd is None and isinstance(cwd, str) and cwd:
            self.cwd = cwd
        kind = payload.get("type")
        if kind == "ai-title":
            for key in TITLE_KEYS:
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    self.title = value.strip()
                    break
            return
        if payload.get("isSidechain") or payload.get("parent_tool_use_id"):
            return
        if kind == "user" and self.first_user_text is None and not payload.get("isMeta"):
            self.first_user_text = _first_text(payload)
        if kind == "assistant":
            self.answered = True
            message = payload.get("message")
            if isinstance(message, dict):
                model = message.get("model")
                if isinstance(model, str) and model and not model.startswith("<"):
                    self.model = model
                content = message.get("content")
                if isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            tool_input = block.get("input")
                            self.now = summarize_tool_use(
                                block.get("name") if isinstance(block.get("name"), str) else None,
                                tool_input if isinstance(tool_input, dict) else None,
                            )
        if kind in ("assistant", "user", "result"):
            self.insight.feed(seq, payload)


def unit_shape(raw: bytes) -> tuple[str | None, str | None, bool]:
    """``(type, assistant message id, attaches to the previous message)`` of a line."""
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return None, None, False
    if not isinstance(payload, dict) or payload.get("type") not in ("user", "assistant"):
        return None, None, False
    if payload.get("isMeta"):
        return None, None, False
    kind = payload["type"]
    message = payload.get("message")
    if payload.get("isSidechain"):
        return kind, None, True  # belongs to the Task call of the current message
    if kind == "user":
        content = message.get("content") if isinstance(message, dict) else None
        results_only = (
            isinstance(content, list)
            and bool(content)
            and all(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
        )
        return kind, None, results_only
    message_id = message.get("id") if isinstance(message, dict) else None
    return kind, message_id if isinstance(message_id, str) else None, False


def _first_text(payload: dict[str, Any]) -> str | None:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.strip() or None
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    return None


class TaskTracker:
    """Track open top-level ``Task`` calls to attach sidechain messages to them."""

    def __init__(self) -> None:
        self.open: dict[str, None] = {}

    def observe(self, payload: dict[str, Any]) -> None:
        if payload.get("isSidechain"):
            return
        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") in SUBAGENT_TOOLS:
                tool_use_id = block.get("id")
                if isinstance(tool_use_id, str):
                    self.open[tool_use_id] = None
            elif block.get("type") == "tool_result":
                self.open.pop(str(block.get("tool_use_id")), None)

    def parent_for(self, payload: dict[str, Any]) -> str | None:
        explicit = payload.get("parent_tool_use_id")
        if isinstance(explicit, str) and explicit:
            return explicit
        if len(self.open) == 1:
            return next(iter(self.open))
        return None


def parse_transcript_line(
    seq: int, raw: bytes, tracker: TaskTracker, *, emit: bool
) -> list[ChassisEvent]:
    """Events for one transcript line; always advances *tracker*."""
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return read_line(seq, raw) if emit else []
    if not isinstance(payload, dict):
        return read_line(seq, raw) if emit else []
    if payload.get("type") not in ("user", "assistant"):
        return []  # unknown line types are ignored
    sidechain = bool(payload.get("isSidechain"))
    parent = tracker.parent_for(payload) if sidechain else None
    tracker.observe(payload)
    if not emit or payload.get("isMeta"):
        return []
    if sidechain and parent is None:
        return []
    events = read_line(seq, raw)
    for event in events:
        if sidechain:
            event.parent_tool_call_id = parent
    return events
