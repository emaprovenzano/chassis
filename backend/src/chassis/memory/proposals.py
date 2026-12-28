"""User-memory proposals: what an agent asked to change, waiting for the user's click.

Machine-local state in ``~/.local/state/chassis/user-proposals.sqlite`` (stdlib ``sqlite3``).
Nothing here touches the memory files: applying a proposal is the store's normal write.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
from pathlib import Path
from typing import Any

from .sqlitedb import connect, now_seconds

STATUSES = ("pending", "applied", "rejected", "stale")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    session_id TEXT NULL,
    tool TEXT NOT NULL,
    path TEXT NOT NULL,
    args TEXT NOT NULL,
    base_version TEXT NULL,
    before_text TEXT NOT NULL,
    after_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','applied','rejected','stale')),
    resolved_at TEXT NULL
)
"""


class ProposalStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        return connect(self.db_path, _SCHEMA)

    def add(
        self,
        tool: str,
        path: str,
        args: dict[str, Any],
        base_version: str | None,
        before: str,
        after: str,
        session_id: str | None,
    ) -> int:
        conn = self._connect()
        try:
            with conn:
                cursor = conn.execute(
                    "INSERT INTO proposals (created_at, session_id, tool, path, args, "
                    "base_version, before_text, after_text) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        now_seconds(),
                        session_id,
                        tool,
                        path,
                        json.dumps(args),
                        base_version,
                        before,
                        after,
                    ),
                )
                return int(cursor.lastrowid or 0)
        finally:
            conn.close()

    def get(self, proposal_id: int) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM proposals WHERE id = ?", (proposal_id,))
        return rows[0] if rows else None

    def list(self, status: str | None = "pending", limit: int = 100) -> list[dict[str, Any]]:
        if status is None:
            return self._query("SELECT * FROM proposals ORDER BY id DESC LIMIT ?", (limit,))
        return self._query(
            "SELECT * FROM proposals WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit)
        )

    def count_pending(self) -> int:
        rows = self._query("SELECT COUNT(*) AS n FROM proposals WHERE status='pending'")
        return int(rows[0]["n"])

    def resolve(self, proposal_id: int, status: str) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    "UPDATE proposals SET status = ?, resolved_at = ? WHERE id = ?",
                    (status, now_seconds(), proposal_id),
                )
        finally:
            conn.close()

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> builtins.list[dict[str, Any]]:
        if not self.db_path.exists():
            return [{"n": 0}] if "COUNT" in sql else []
        conn = self._connect()
        try:
            rows = [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()
        for row in rows:
            if "args" in row:
                row["args"] = json.loads(row["args"])
        return rows
