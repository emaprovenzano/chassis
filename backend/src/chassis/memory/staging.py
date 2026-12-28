"""Memory staging queue: notes the agents queued, waiting for the user in the Memory tab.

The file is ``<state>/projects/<id>/staging.sqlite``; nothing applies a note by itself.

Machine-local state (stdlib ``sqlite3``); never lives inside the meta repo.
"""

from __future__ import annotations

import builtins
import sqlite3
from pathlib import Path
from typing import Any

from .errors import StoreError
from .repository import BLOB_RE, SECRET_RE
from .sqlitedb import connect, now_seconds

KINDS = ("remember", "update", "forget")
STATUSES = ("pending", "flushed", "rejected")
MAX_TEXT = 2000
MAX_TARGET = 500
DEFAULT_LIMIT = 50
MAX_LIMIT = 500

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    session_id TEXT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('remember','update','forget')),
    text TEXT NOT NULL,
    target TEXT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','flushed','rejected')),
    reason TEXT NULL,
    commit_sha TEXT NULL,
    flushed_at TEXT NULL
)
"""


class StagingQueue:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        return connect(self.db_path, _SCHEMA)

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            return [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()

    def add(
        self,
        text: str,
        kind: str = "remember",
        target: str | None = None,
        *,
        source: str,
        session_id: str | None = None,
    ) -> int:
        if kind not in KINDS:
            raise StoreError("bad_kind")
        if not isinstance(text, str) or not text.strip():
            raise StoreError("bad_text")
        if len(text) > MAX_TEXT:
            raise StoreError("too_long")
        if target is not None and len(target) > MAX_TARGET:
            raise StoreError("too_long")
        if SECRET_RE.search(text) or BLOB_RE.search(text):
            raise StoreError("rejected:secret")
        if target is not None and (SECRET_RE.search(target) or BLOB_RE.search(target)):
            raise StoreError("rejected:secret")
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO notes (created_at, session_id, source, kind, text, target)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (now_seconds(), session_id or None, source, kind, text, target),
                )
            return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def get(self, note_id: int) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM notes WHERE id = ?", (note_id,))
        return rows[0] if rows else None

    def pending(self) -> list[dict[str, Any]]:
        return self._query("SELECT * FROM notes WHERE status = 'pending' ORDER BY id")

    def list(
        self,
        status: str | None = None,
        limit: int = DEFAULT_LIMIT,
        before_id: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            if status not in STATUSES:
                raise StoreError("bad_status")
            clauses.append("status = ?")
            params.append(status)
        if before_id is not None:
            clauses.append("id < ?")
            params.append(before_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, MAX_LIMIT)))
        return self._query(f"SELECT * FROM notes{where} ORDER BY id DESC LIMIT ?", tuple(params))

    def mark(
        self,
        note_id: int,
        status: str,
        reason: str | None = None,
        commit_sha: str | None = None,
    ) -> None:
        if status not in STATUSES:
            raise StoreError("bad_status")
        flushed_at = now_seconds() if status != "pending" else None
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE notes SET status = ?, reason = ?, commit_sha = ?, flushed_at = ?"
                    " WHERE id = ?",
                    (status, reason, commit_sha, flushed_at, note_id),
                )
            if cur.rowcount == 0:
                raise StoreError("not_found")
        finally:
            conn.close()

    def ids_by_commit(self, shas: builtins.list[str]) -> dict[str, builtins.list[int]]:
        """Note ids per ``commit_sha`` for the given commits."""
        if not shas:
            return {}
        marks = ",".join("?" * len(shas))
        rows = self._query(
            f"SELECT id, commit_sha FROM notes WHERE commit_sha IN ({marks}) ORDER BY id",
            tuple(shas),
        )
        out: dict[str, list[int]] = {}
        for row in rows:
            out.setdefault(row["commit_sha"], []).append(row["id"])
        return out

    def mark_undone(self, commit_sha: str) -> int:
        """Flag the notes applied by *commit_sha* as undone; status stays as it is.

        A note applied by the extraction itself (reason ``auto``) does not go back to the queue.
        """
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE notes SET reason = CASE WHEN reason = 'auto' THEN 'auto-undone'"
                    " ELSE 'undone' END WHERE commit_sha = ?",
                    (commit_sha,),
                )
            return cur.rowcount
        finally:
            conn.close()
