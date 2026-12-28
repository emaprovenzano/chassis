"""Claude plan windows (5 hours, week), from the rate-limit lines the agent sends in a session.

The windows are kept in memory and in ``usage.json``, so the last known figures still show,
marked stale, after a restart. A statusline file, when the user set one, feeds the same windows.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ...connections.connection import Connection
from ..store import UsageStore
from .statusline import read_statusline

RATE_LIMIT_NAMES: dict[str | None, str] = {
    "five_hour": "5h",
    "seven_day": "week",
    "seven_day_opus": "opus",
    "seven_day_sonnet": "sonnet",
    "overage": "overage",
}
#: Only the plan windows are kept on disk.
SAVED_WINDOWS = ("5h", "week")
SOURCE = "claude-limits"


class ClaudeLimitsSource:
    def __init__(
        self,
        store: UsageStore,
        *,
        statusline_file: Path | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._statusline = Path(statusline_file).expanduser() if statusline_file else None
        self._now = now or (lambda: datetime.now(UTC))
        self._live: dict[str, dict[str, dict[str, Any]]] = {}
        self._stamp: dict[str, str] = {}

    def record(self, connection_id: str, payload: dict[str, Any]) -> None:
        """Take one ``rate_limit`` line of a session."""
        name = RATE_LIMIT_NAMES.get(payload.get("rate_limit_type"))
        utilization = payload.get("utilization")
        if (
            name is None
            or isinstance(utilization, bool)
            or not isinstance(utilization, (int, float))
        ):
            return
        resets_at = payload.get("resets_at")
        window = {
            "name": name,
            "used_percentage": round(float(utilization) * 100.0, 1),
            "resets_at": (
                datetime.fromtimestamp(resets_at, UTC).isoformat()
                if isinstance(resets_at, (int, float)) and not isinstance(resets_at, bool)
                else None
            ),
        }
        self._live.setdefault(connection_id, {})[name] = window
        self._stamp[connection_id] = self._now().isoformat()
        self._save(connection_id, [window], self._stamp[connection_id])

    def entry(self, connection: Connection) -> dict[str, Any] | None:
        windows: list[dict[str, Any]] = []
        updated_at: str | None = None
        if self._statusline is not None:
            windows, updated_at = read_statusline(self._statusline, now=self._now().timestamp())
        if not windows:
            windows = list(self._live.get(connection.id, {}).values())
            updated_at = self._stamp.get(connection.id)
        row: dict[str, Any] = {
            "connection": connection.id,
            "label": connection.label,
            "kind": "windows",
            "source": SOURCE,
        }
        if windows:
            self._save(connection.id, windows, updated_at)
            return {**row, "windows": windows, "updated_at": updated_at}
        saved = self._store.get("windows", connection.id)
        if saved and saved.get("items"):
            return {
                **row,
                "windows": list(saved["items"]),
                "updated_at": saved.get("updated_at"),
                "stale": True,
            }
        return None

    def due(self, connection: Connection) -> bool:
        return False

    def refresh(self, connection: Connection) -> None:
        """Nothing to read: the windows come from sessions and the statusline file."""

    def _save(self, connection_id: str, windows: list[dict[str, Any]], stamp: str | None) -> None:
        saved = self._store.get("windows", connection_id) or {}
        items = {w["name"]: w for w in saved.get("items", []) if isinstance(w, dict)}
        for window in windows:
            if window["name"] in SAVED_WINDOWS:
                items[window["name"]] = dict(window)
        self._store.put(
            "windows",
            connection_id,
            {"items": list(items.values()), "updated_at": stamp or self._now().isoformat()},
        )
