"""Antigravity usage, cached: the four windows ``agy usage`` prints.

Signed in, ``agy usage`` prints one tab-separated line for each window
(``<family>\\t<window>\\t<NN>%\\t<ISO reset or empty>``); signed out it exits 1 and asks to sign
in. Only the window name, the percentage left and the reset time are kept.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from typing import Any

from ...connections.connection import Connection
from ...core import userdirs
from ...core.procs import resolve_executable, spawn_argv
from ..store import UsageStore

SOURCE = "antigravity-quota"
TIMEOUT_S = 8.0
TTL_S = 60.0
CLI_ID = "cli"

FIVE_HOURS = "Five Hour Limit Remaining"
WEEK = "Weekly Limit Remaining"
GEMINI = "Gemini Models"


def _window(family: str, window: str) -> str | None:
    """The row name for one family and window, or ``None`` when the line is not a window."""
    if window == FIVE_HOURS:
        return "5h" if family == GEMINI else "other-5h"
    if window == WEEK:
        return "week" if family == GEMINI else "other-week"
    return None


def parse_usage(text: str) -> list[dict[str, Any]]:
    """The windows in *text*: four fields per line, any other line skipped."""
    windows: list[dict[str, Any]] = []
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) != 4:
            continue
        family, window, remaining, reset = (field.strip() for field in fields)
        name = _window(family, window)
        if name is None:
            continue
        try:
            left = int(remaining.removesuffix("%"))
        except ValueError:
            continue
        windows.append(
            {
                "name": name,
                "used_percentage": 100 - left,
                "resets_at": reset or None,
            }
        )
    return windows


def read_antigravity_usage() -> list[dict[str, Any]] | None:
    """``agy usage``: its windows, or ``None`` when the command fails or is signed out."""
    try:
        command = spawn_argv(resolve_executable("agy"), ["usage"])
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            stdin=subprocess.DEVNULL,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return parse_usage(completed.stdout) or None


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


class AntigravityUsageSource:
    def __init__(
        self,
        store: UsageStore,
        *,
        read: Callable[[], list[dict[str, Any]] | None] = read_antigravity_usage,
        clock: Callable[[], float] | None = None,
        ttl_s: float = TTL_S,
    ) -> None:
        self._store = store
        self._read = read
        self._clock = clock or time.monotonic
        self._ttl = ttl_s
        self._value: list[dict[str, Any]] | None = None
        self._checked: float | None = None
        self._stale = False
        self._load()

    def _load(self) -> None:
        saved = self._store.get("antigravity", CLI_ID)
        if saved is None or "windows" not in saved:
            return
        windows = saved.get("windows")
        if (
            not isinstance(windows, list)
            or not windows
            or not all(_valid_window(window) for window in windows)
        ):
            return
        self._value = windows
        self._stale = True

    def entry(self, connection: Connection) -> dict[str, Any] | None:
        if self._value is None:
            return None
        row: dict[str, Any] = {
            "connection": connection.id,
            "label": connection.label,
            "kind": "windows",
            "source": SOURCE,
            "windows": self._value,
            "updated_at": None,
        }
        if self._stale:
            row["stale"] = True
        return row

    def due(self, connection: Connection) -> bool:
        return self._checked is None or self._clock() - self._checked >= self._ttl

    def refresh(self, connection: Connection) -> None:
        self._checked = self._clock()
        value = self._read()
        if value is None:
            self._stale = self._value is not None
            return
        self._value = value
        self._stale = False
        self._store.put("antigravity", CLI_ID, {"windows": value})
