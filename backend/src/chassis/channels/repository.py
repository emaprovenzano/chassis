"""Channel state: two sessions exchanging messages, in ``<state>/channels.sqlite``.

Machine-local state (stdlib ``sqlite3``, WAL), next to ``staging.sqlite``; never in the meta repo.
The store is plain CRUD: transitions, the delivery loop and the loop guard live in
``channels/service.py``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

CHANNEL_STATUSES = ("open", "paused", "closed")
MESSAGE_STATUSES = ("draft", "pending", "delivered", "dropped")
MESSAGE_KINDS = ("message", "gate", "system")
MAX_TEXT = 8000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY,
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','paused','closed')),
    opened_by TEXT NOT NULL,
    auto_messages INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (a < b)
);
CREATE UNIQUE INDEX IF NOT EXISTS channels_pair ON channels(a, b) WHERE status != 'closed';
CREATE TABLE IF NOT EXISTS worker_owners (
    worker TEXT PRIMARY KEY,
    owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_messages (
    id INTEGER PRIMARY KEY,
    channel_id TEXT NULL,
    draft_id TEXT NULL UNIQUE,
    from_session TEXT NOT NULL,
    to_session TEXT NULL,
    kind TEXT NOT NULL DEFAULT 'message' CHECK (kind IN ('message','gate','system')),
    text TEXT NOT NULL,
    target TEXT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','pending','delivered','dropped')),
    priority INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NULL,
    payload TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    delivered_at TEXT NULL
);
CREATE INDEX IF NOT EXISTS messages_target
    ON channel_messages(to_session, status, priority DESC, id);
CREATE INDEX IF NOT EXISTS messages_channel ON channel_messages(channel_id, id);
"""


def now() -> str:
    """ISO UTC timestamp, seconds precision: one shape for every row and event."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Channel:
    id: str
    a: str
    b: str
    status: str
    opened_by: str
    auto_messages: int
    created_at: str
    updated_at: str

    def members(self) -> tuple[str, str]:
        return self.a, self.b

    def other(self, session_id: str) -> str | None:
        if session_id == self.a:
            return self.b
        if session_id == self.b:
            return self.a
        return None

    def includes(self, session_id: str) -> bool:
        return session_id in (self.a, self.b)


@dataclass(frozen=True)
class Message:
    id: int
    channel_id: str | None
    draft_id: str | None
    from_session: str
    to_session: str | None
    kind: str
    text: str
    target: str | None
    status: str
    priority: int
    attempts: int
    last_error: str | None
    payload: str | None
    created_at: str
    updated_at: str
    delivered_at: str | None


def _channel(row: sqlite3.Row) -> Channel:
    return Channel(**dict(row))


def _message(row: sqlite3.Row) -> Message:
    return Message(**dict(row))


class ChannelStore:
    """One SQLite file with the channels and their messages."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_SCHEMA)
        return conn

    def _one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        conn = self._connect()
        try:
            return cast(sqlite3.Row | None, conn.execute(sql, params).fetchone())
        finally:
            conn.close()

    def _all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        conn = self._connect()
        try:
            return list(conn.execute(sql, params))
        finally:
            conn.close()

    def _write(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(sql, params)
            return int(cur.rowcount or 0)
        finally:
            conn.close()

    # -- channels -------------------------------------------------------

    def get_channel(self, channel_id: str) -> Channel | None:
        row = self._one("SELECT * FROM channels WHERE id = ?", (channel_id,))
        return _channel(row) if row else None

    def channel_between(self, first: str, second: str) -> Channel | None:
        """The open or paused channel of a pair (a closed one does not count as existing)."""
        a, b = sorted((first, second))
        row = self._one(
            "SELECT * FROM channels WHERE a = ? AND b = ? AND status IN ('open','paused')",
            (a, b),
        )
        return _channel(row) if row else None

    def find_channel(self, first: str, second: str) -> Channel | None:
        """The most recent channel of a pair, closed included (the draft flow checks its status)."""
        a, b = sorted((first, second))
        row = self._one(
            "SELECT * FROM channels WHERE a = ? AND b = ? ORDER BY updated_at DESC LIMIT 1",
            (a, b),
        )
        return _channel(row) if row else None

    def confirm_draft(
        self, message_id: int, *, channel_id: str, to_session: str, text: str
    ) -> Message | None:
        """Turn a draft row into a pending message of *channel_id* aimed at *to_session*."""
        self._write(
            "UPDATE channel_messages SET channel_id = ?, to_session = ?, text = ?, status ="
            " 'pending', updated_at = ? WHERE id = ? AND status = 'draft'",
            (channel_id, to_session, text, now(), message_id),
        )
        return self.get_message(message_id)

    def owner_of(self, worker: str) -> str | None:
        """The session a worker works for: who opened it, not who wrote to it later."""
        row = self._one("SELECT owner FROM worker_owners WHERE worker = ?", (worker,))
        return str(row["owner"]) if row else None

    def set_owner(self, worker: str, owner: str) -> None:
        self._write(
            "INSERT INTO worker_owners (worker, owner) VALUES (?, ?)"
            " ON CONFLICT (worker) DO UPDATE SET owner = excluded.owner",
            (worker, owner),
        )

    def reset_closed(self, session_id: str) -> None:
        """A user action also clears the counters a new channel of the pair would take over."""
        self._write(
            "UPDATE channels SET auto_messages = 0 WHERE status = 'closed' AND (a = ? OR b = ?)",
            (session_id, session_id),
        )

    def create_channel(self, channel_id: str, first: str, second: str, opened_by: str) -> Channel:
        """A new channel; it goes on counting from the pair's last one, for the loop guard."""
        a, b = sorted((first, second))
        stamp = now()
        last = self.find_channel(first, second)
        self._write(
            "INSERT INTO channels"
            " (id, a, b, status, opened_by, auto_messages, created_at, updated_at)"
            " VALUES (?, ?, ?, 'open', ?, ?, ?, ?)",
            (channel_id, a, b, opened_by, last.auto_messages if last else 0, stamp, stamp),
        )
        channel = self.get_channel(channel_id)
        assert channel is not None
        return channel

    def list_channels(self, status: str | None = None) -> list[Channel]:
        if status is not None:
            rows = self._all(
                "SELECT * FROM channels WHERE status = ? ORDER BY updated_at DESC, rowid DESC",
                (status,),
            )
        else:
            rows = self._all("SELECT * FROM channels ORDER BY updated_at DESC, rowid DESC")
        return [_channel(row) for row in rows]

    def channels_for(self, session_id: str) -> list[Channel]:
        rows = self._all(
            "SELECT * FROM channels WHERE a = ? OR b = ? ORDER BY updated_at DESC, rowid DESC",
            (session_id, session_id),
        )
        return [_channel(row) for row in rows]

    def set_channel_status(self, channel_id: str, status: str) -> Channel | None:
        if status not in CHANNEL_STATUSES:
            raise ValueError(f"bad channel status: {status}")
        self._write(
            "UPDATE channels SET status = ?, updated_at = ? WHERE id = ?",
            (status, now(), channel_id),
        )
        return self.get_channel(channel_id)

    def touch(self, channel_id: str, *, auto_messages: int | None = None) -> None:
        if auto_messages is None:
            self._write("UPDATE channels SET updated_at = ? WHERE id = ?", (now(), channel_id))
        else:
            self._write(
                "UPDATE channels SET auto_messages = ?, updated_at = ? WHERE id = ?",
                (auto_messages, now(), channel_id),
            )

    # -- messages -------------------------------------------------------

    def add_message(
        self,
        *,
        from_session: str,
        text: str,
        status: str,
        channel_id: str | None = None,
        draft_id: str | None = None,
        to_session: str | None = None,
        kind: str = "message",
        target: str | None = None,
        payload: str | None = None,
        priority: int = 0,
    ) -> Message:
        if status not in MESSAGE_STATUSES:
            raise ValueError(f"bad message status: {status}")
        if kind not in MESSAGE_KINDS:
            raise ValueError(f"bad message kind: {kind}")
        if not text:
            raise ValueError("a message needs text")
        if len(text) > MAX_TEXT:
            raise ValueError(f"a message is limited to {MAX_TEXT} characters")
        stamp = now()
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO channel_messages (channel_id, draft_id, from_session, to_session,"
                    " kind, text, target, status, priority, payload, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        channel_id,
                        draft_id,
                        from_session,
                        to_session,
                        kind,
                        text,
                        target,
                        status,
                        priority,
                        payload,
                        stamp,
                        stamp,
                    ),
                )
            message_id = int(cur.lastrowid or 0)
        finally:
            conn.close()
        message = self.get_message(message_id)
        assert message is not None
        return message

    def get_message(self, message_id: int) -> Message | None:
        row = self._one("SELECT * FROM channel_messages WHERE id = ?", (message_id,))
        return _message(row) if row else None

    def get_draft(self, draft_id: str) -> Message | None:
        row = self._one("SELECT * FROM channel_messages WHERE draft_id = ?", (draft_id,))
        return _message(row) if row else None

    def update_message(self, message_id: int, **fields: Any) -> Message | None:
        if not fields:
            return self.get_message(message_id)
        allowed = {"status", "priority", "attempts", "last_error", "text", "delivered_at"}
        changes = {key: value for key, value in fields.items() if key in allowed}
        if not changes:
            return self.get_message(message_id)
        changes["updated_at"] = now()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        self._write(
            f"UPDATE channel_messages SET {assignments} WHERE id = ?",
            (*changes.values(), message_id),
        )
        return self.get_message(message_id)

    def mark_delivered(self, message_id: int) -> Message | None:
        stamp = now()
        self._write(
            "UPDATE channel_messages SET status = 'delivered', delivered_at = ?, updated_at = ?,"
            " priority = 0 WHERE id = ?",
            (stamp, stamp, message_id),
        )
        return self.get_message(message_id)

    def next_pending(self, target_session: str) -> Message | None:
        row = self._one(
            "SELECT * FROM channel_messages WHERE to_session = ? AND status = 'pending'"
            " ORDER BY priority DESC, id ASC LIMIT 1",
            (target_session,),
        )
        return _message(row) if row else None

    def pending_count(self, target_session: str) -> int:
        row = self._one(
            "SELECT COUNT(*) AS n FROM channel_messages"
            " WHERE to_session = ? AND status = 'pending'",
            (target_session,),
        )
        return int(row["n"]) if row else 0

    def pending_for_channel(self, channel_id: str) -> list[Message]:
        rows = self._all(
            "SELECT * FROM channel_messages WHERE channel_id = ? AND status = 'pending'"
            " ORDER BY id",
            (channel_id,),
        )
        return [_message(row) for row in rows]

    def messages_for(self, channel_id: str, limit: int = 200) -> list[Message]:
        """The newest *limit* messages of a channel, oldest first; drafts never appear."""
        rows = self._all(
            "SELECT * FROM ("
            "SELECT * FROM channel_messages"
            " WHERE channel_id = ? AND status != 'draft'"
            " ORDER BY id DESC LIMIT ?"
            ") ORDER BY id ASC",
            (channel_id, limit),
        )
        return [_message(row) for row in rows]

    def last_message_at(self, channel_id: str) -> str | None:
        row = self._one(
            "SELECT MAX(updated_at) AS last FROM channel_messages WHERE channel_id = ?",
            (channel_id,),
        )
        value = row["last"] if row else None
        return value if isinstance(value, str) else None

    def drop_pending(self, channel_id: str, reason: str) -> list[Message]:
        messages = self.pending_for_channel(channel_id)
        for message in messages:
            self.update_message(message.id, status="dropped", last_error=reason)
        return [self.get_message(message.id) or message for message in messages]
