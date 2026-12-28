"""OpenCode usage, cached: the Go plan windows when the Console account has them, else
``opencode stats`` (sessions, tokens and cost).

The windows come from ``opencode api GET /api/experimental/usage/limits``; only the three
``{percent, limited, resetsAt}`` triples are kept, never the workspace id, name or URL. When the
Go windows are missing the row says why: the Console login is gone (``console``) or
the account has no Go plan (``plan``), so the UI's hint can be the right one.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ...connections.connection import Connection
from ...core import userdirs
from ...core.procs import resolve_executable, spawn_argv
from ..store import UsageStore

SOURCE = "opencode-stats"
GO_SOURCE = "opencode-go"
GO_WINDOWS = {"rolling": "5h", "weekly": "week", "monthly": "month"}
TIMEOUT_S = 8.0
DAYS = 7
TTL_S = 60.0
CLI_ID = "cli"
STATS_KEYS = {
    "sessions",
    "prompts",
    "tokens_in",
    "tokens_out",
    "cache_read",
    "cost_usd",
    "updated_at",
}


def _run_json(args: list[str]) -> Any:
    """``opencode <args>`` in a child with a timeout: its stdout as JSON, else ``None``."""
    try:
        command = spawn_argv(resolve_executable("opencode"), args)
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        return json.loads(completed.stdout or "")
    except ValueError:
        return None


#: What a gone Console login prints (``OpencodeConsole.SignedOut``).
CONSOLE_SIGNED_OUT = ("signedout", "signed out", "not authenticated", "unauthorized", "401")
#: Why the Go windows are missing: the Console login, or no Go plan on the account.
MISSING_CONSOLE = "console"
MISSING_PLAN = "plan"


def read_opencode_go_usage() -> tuple[list[dict[str, Any]] | None, str | None]:
    """The Go plan windows of the Console account, and why there are none when there are none.

    ``"console"``: the Console login is gone (the call says SignedOut); ``"plan"``: the
    account answered and has no Go plan; ``None``: the call told us nothing either way.
    """
    # Never start OpenCode's shared service; a stuck one blocks every acp session/new.
    try:
        command = spawn_argv(
            resolve_executable("opencode"),
            ["--standalone", "api", "GET", "/api/experimental/usage/limits"],
        )
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    text = f"{completed.stdout}\n{completed.stderr}".lower()
    if any(marker.replace(" ", "") in "".join(text.split()) for marker in CONSOLE_SIGNED_OUT):
        return None, MISSING_CONSOLE
    try:
        data: Any = json.loads(completed.stdout or "")
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    payload = data.get("data")
    if not isinstance(payload, dict):
        return None, MISSING_PLAN
    go = payload.get("go")
    if not isinstance(go, dict):
        return None, MISSING_PLAN
    windows: list[dict[str, Any]] = []
    for key, name in GO_WINDOWS.items():
        item = go.get(key)
        if not isinstance(item, dict):
            continue
        percent = item.get("percent")
        if isinstance(percent, bool) or not isinstance(percent, (int, float)):
            continue
        resets = item.get("resetsAt")
        windows.append(
            {
                "name": name,
                "used_percentage": 100.0 if item.get("limited") is True else float(percent),
                "resets_at": (
                    datetime.fromtimestamp(resets / 1000, UTC).isoformat()
                    if isinstance(resets, (int, float)) and not isinstance(resets, bool)
                    else None
                ),
            }
        )
    if not windows:
        return None, MISSING_PLAN
    return windows, None


def read_opencode_stats() -> dict[str, Any] | None:
    """``opencode stats --json``: only numbers, never a key."""
    data = _run_json(["stats", "--json", "--days", str(DAYS)])
    if not isinstance(data, dict):
        return None
    raw_tokens = data.get("tokens")
    tokens = raw_tokens if isinstance(raw_tokens, dict) else {}
    raw_cache = tokens.get("cache")
    cache = raw_cache if isinstance(raw_cache, dict) else {}
    cost = data.get("cost")
    return {
        "sessions": data.get("sessions"),
        "prompts": data.get("prompts"),
        "tokens_in": tokens.get("input"),
        "tokens_out": tokens.get("output"),
        "cache_read": cache.get("read"),
        "cost_usd": float(cost) if isinstance(cost, (int, float)) else None,
        "updated_at": None,
    }


def _valid_window(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    name = value.get("name")
    pct = value.get("used_percentage")
    resets = value.get("resets_at")
    return (
        isinstance(name, str)
        and not isinstance(pct, bool)
        and isinstance(pct, (int, float))
        and (resets is None or isinstance(resets, str))
    )


def _valid_stats(value: dict[str, Any]) -> bool:
    if set(value) != STATS_KEYS:
        return False
    for key in STATS_KEYS - {"updated_at"}:
        item = value.get(key)
        if item is not None and (isinstance(item, bool) or not isinstance(item, (int, float))):
            return False
    updated = value.get("updated_at")
    return updated is None or isinstance(updated, str)


class OpenCodeStatsSource:
    def __init__(
        self,
        store: UsageStore,
        *,
        read: Callable[[], dict[str, Any] | None] = read_opencode_stats,
        read_go: Callable[[], tuple[list[dict[str, Any]] | None, str | None]] = (
            read_opencode_go_usage
        ),
        clock: Callable[[], float] | None = None,
        ttl_s: float = TTL_S,
    ) -> None:
        self._store = store
        self._read = read
        self._read_go = read_go
        self._clock = clock or time.monotonic
        self._ttl = ttl_s
        self._value: dict[str, Any] | None = None
        self._checked: float | None = None
        self._stale = False
        #: Why the Go windows are missing, when the last read said so.
        self._go_missing: str | None = None
        self._load()

    def _load(self) -> None:
        saved = self._store.get("opencode", CLI_ID)
        if saved is None or "value" not in saved or "go_missing" not in saved:
            return
        value = saved.get("value")
        go_missing = saved.get("go_missing")
        if not isinstance(value, dict):
            return
        if go_missing is not None and not isinstance(go_missing, str):
            return
        if value.get("kind") == "windows":
            windows = value.get("windows")
            if (
                value.get("source") != GO_SOURCE
                or not isinstance(windows, list)
                or not windows
                or not all(_valid_window(window) for window in windows)
            ):
                return
        elif not _valid_stats(value):
            return
        self._value = value
        self._go_missing = go_missing
        self._stale = True

    def entry(self, connection: Connection) -> dict[str, Any] | None:
        if self._value is None:
            return None
        row: dict[str, Any] = {
            "connection": connection.id,
            "label": connection.label,
            "kind": "stats",
            "source": SOURCE,
            **self._value,
        }
        if self._stale:
            row["stale"] = True
        if row["kind"] == "stats" and self._go_missing:
            row["go_missing"] = self._go_missing
        return row

    def due(self, connection: Connection) -> bool:
        return self._checked is None or self._clock() - self._checked >= self._ttl

    def refresh(self, connection: Connection) -> None:
        self._checked = self._clock()
        windows, missing = self._read_go()
        self._go_missing = None if windows else missing
        value = (
            {"kind": "windows", "source": GO_SOURCE, "windows": windows, "updated_at": None}
            if windows
            else self._read()
        )
        if value is None:
            self._stale = self._value is not None
            return
        self._value = value
        self._stale = False
        self._store.put("opencode", CLI_ID, {"value": value, "go_missing": self._go_missing})
