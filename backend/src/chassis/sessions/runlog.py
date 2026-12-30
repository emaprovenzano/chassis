"""The files of one session: its run log (``<id>.jsonl``) and its meta (``<id>.meta.json``)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core import atomic
from ..core.timeutil import now_iso
from ..runs.logline import read_line
from ..runs.redact import Redactor
from ..runs.tool_view import ToolViews


def count_lines(path: Path) -> int:
    try:
        return path.read_bytes().count(b"\n")
    except OSError:
        return 0


class RunLog:
    """Owns the line counter and the writes; the session decides what goes in."""

    def __init__(self, runs_dir: Path, session_id: str, redactor: Redactor) -> None:
        self.meta_path = runs_dir / f"{session_id}.meta.json"
        self.log_path = runs_dir / f"{session_id}.jsonl"
        self.redactor = redactor
        self._line_count = count_lines(self.log_path)
        #: What the log already held when the session was loaded: 0 for one just created.
        self.initial_lines = self._line_count
        #: The chassis view of the session's tool calls, kept as the log goes.
        self._views = ToolViews()

    def append(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Write one (redacted) line and return the events it carries, for the live feed."""
        if payload.get("source") != "acp" and "timestamp" not in payload:
            # Most stream-json lines carry no time (thinking, tool calls): stamp the receive time so
            # the UI can say "Thought for 12 s".
            payload = {**payload, "timestamp": now_iso()}
        elif payload.get("source") == "acp":
            view = self._views.annotate(payload)
            if view is not None:
                payload = {**payload, "tool_view": view}
        line = json.dumps(self.redactor.value(payload), ensure_ascii=False)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        seq = self._line_count
        self._line_count += 1
        return [event.model_dump(mode="json") for event in read_line(seq, line)]

    def write_meta(self, data: dict[str, Any]) -> None:
        tmp_path = self.meta_path.with_name(f"{self.meta_path.name}.tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        atomic.replace(tmp_path, self.meta_path)


def session_meta(session: Any) -> dict[str, Any]:
    """The contents of ``<id>.meta.json`` for a live session."""
    data = {
        "run_id": session.id,
        "task": session.title or "session",
        "kind": "session",
        "connection": session.connection,
        "harness": session.harness,
        "model": session.model,
        "cwd": session.cwd,
        "status": session.status,
        "started_at": session.started_at.isoformat(),
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "title": session.title,
        "permission_mode": session.permission_mode,
        "config_options": session.config_options or None,
        "engine_session_id": session.engine_session_id,
        "error": session.error,
        "live": session.is_live(),
    }
    if session.available_commands:
        data["available_commands"] = [
            command.model_dump() for command in session.available_commands
        ]
    if session.parent is not None:
        data["parent"] = session.parent
    data["session_kind"] = session.kind
    if session.spec is not None:
        data["spec"] = session.spec
    if session.worktrees:
        data["worktrees"] = [item.model_dump() for item in session.worktrees]
        data["worktree"] = session.worktrees[0].path
        data["branch"] = session.worktrees[0].branch
    if session.hidden:
        data["hidden"] = True
    if session.done_pending_check:
        data["done_pending_check"] = True
    if session.title_by_user:
        data["title_by_user"] = True
    data["chassis_tools"] = bool(session.chassis_tools)
    if session.resumed_from is not None:
        data["resumed_from"] = session.resumed_from
        data["resumed_from_lines"] = session.resumed_from_lines
    data["question"] = (
        session.question.model_dump(mode="json") if session.question is not None else None
    )
    return data
