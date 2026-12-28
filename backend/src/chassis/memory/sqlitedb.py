"""The SQLite files of the memory (staging queue, proposals): one way to open them."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def now_seconds() -> str:
    """The current UTC time, ISO, to the second (the format these tables store)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(db_path: Path, schema: str) -> sqlite3.Connection:
    """Open *db_path* (its folder made), rows as mappings, WAL, and *schema* applied."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(schema)
    return conn
