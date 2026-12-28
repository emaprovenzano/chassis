"""Where the start-up time of a session went: one log line at the first answer."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from ..core import logs


def ms_since(since: float) -> int:
    """Milliseconds since *since* (``time.monotonic()``), as an int."""
    return int((time.monotonic() - since) * 1000)


class TurnTiming:
    """Owns the start-up numbers of one session and logs them once."""

    def __init__(self, session_id: str, engine: str, connection: str) -> None:
        self._session_id = session_id
        self._engine = engine
        self._connection = connection
        self._start: dict[str, int | None] = {
            "create_ms": None,
            "spawn_ms": None,
            "session_new_ms": None,
        }
        self._sent_at: float | None = None
        self._first_event_ms: int | None = None
        self._first_text_ms: int | None = None
        self._logged = False

    def set_start(
        self, *, create_ms: int | None, spawn_ms: int | None, session_new_ms: int | None
    ) -> None:
        """The numbers of this start, logged once at the first turn."""
        self._start = {
            "create_ms": create_ms,
            "spawn_ms": spawn_ms,
            "session_new_ms": session_new_ms,
        }

    def note_sent(self) -> None:
        """The first message was sent (later calls keep the first moment)."""
        if self._sent_at is None:
            self._sent_at = time.monotonic()

    def note_first(self, *, text: bool) -> None:
        if self._sent_at is None or self._logged:
            return
        elapsed = ms_since(self._sent_at)
        if self._first_event_ms is None:
            self._first_event_ms = elapsed
        if text and self._first_text_ms is None:
            self._first_text_ms = elapsed
            self.log()

    def log(self) -> None:
        """One AI_SUPP line per session: where the start-up time went."""
        if self._logged or self._sent_at is None:
            return
        self._logged = True
        logs.event(
            "sessions",
            "session.timing",
            session=self._session_id,
            level=logs.AI_SUPP,
            engine=self._engine,
            connection=self._connection,
            create_ms=self._start.get("create_ms"),
            spawn_ms=self._start.get("spawn_ms"),
            session_new_ms=self._start.get("session_new_ms"),
            first_event_ms=self._first_event_ms,
            first_text_ms=self._first_text_ms,
        )


def log_turn_end(session_id: str, payload: dict[str, Any], started: datetime | None) -> None:
    """One debug line per turn: stop reason and duration, never the text."""
    reason = None
    turn = payload.get("turn")
    if isinstance(turn, dict):
        reason = turn.get("stopReason")
    if reason is None and payload.get("subtype"):
        reason = payload.get("subtype")
    seconds = (datetime.now(UTC) - started).total_seconds() if started else None
    logs.event(
        "sessions",
        "turn.end",
        session=session_id,
        reason=reason or "unknown",
        duration_ms=int(seconds * 1000) if seconds is not None else None,
    )
