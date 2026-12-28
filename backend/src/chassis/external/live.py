"""Detect which external Claude Code sessions have a live process.

[B] ``~/.claude/sessions/<pid>.json`` is an undocumented internal format, so
every field is guarded. The ``*.key`` files next to those registry entries hold
peer tokens and are never opened.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.procs import PROC_FS, WINDOWS, pid_alive, process_state, terminate_tree

PROC_START_TOLERANCE_S = 2.0
REGISTRY_SUFFIX = ".json"


@dataclass(frozen=True)
class LiveSession:
    """A running Claude Code process owning a session."""

    session_id: str
    pid: int
    kind: str | None
    cwd: str | None
    #: ``busy`` while a turn runs, ``idle`` when it ended and the user is next; ``None`` when the
    #: file has no status (older Claude Code builds). [B] observed values, not documented.
    status: str | None = None


def read_proc_start(pid: int) -> int | None:
    """Process start time in clock ticks since boot (field 22 of ``/proc/<pid>/stat``)."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        # comm may contain spaces and parentheses: split after the last ')'.
        fields = text[text.rindex(")") + 2 :].split()
        return int(fields[19])
    except (OSError, ValueError, IndexError):
        return None


#: A stopped (Ctrl+Z) or dead process cannot answer, so it does not hold the session open.
DEAD_STATES = frozenset({"T", "t", "Z", "X"})


def terminate(pid: int) -> None:
    """Send SIGTERM; SIGKILL is never used. Windows has no such signal: it ends the tree."""
    if WINDOWS:
        terminate_tree(pid)
        return
    os.kill(pid, signal.SIGTERM)


def _names_claude(pid: int) -> bool:
    """Whether the command line of *pid* names ``claude`` (``ps``, where there is no ``/proc``)."""
    try:
        out = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return False
    return "claude" in out.lower()


def takeover_refusal(pid: int) -> str | None:
    """Why chassis may not stop *pid* to take its session over, or ``None`` when it may.

    With ``/proc`` the registry entry was matched to the process by its start time. Without it
    that proof is missing, so the pid must be alive and its command line must name ``claude``;
    on Windows chassis does not stop a process it cannot identify.
    """
    if PROC_FS:
        return None
    if WINDOWS:
        return "Taking over a session is not supported on Windows: close Claude Code yourself."
    if pid_alive(pid) and _names_claude(pid):
        return None
    return (
        f"Process {pid} cannot be confirmed to be Claude Code on this system, "
        "so chassis will not stop it: close it yourself."
    )


def _boot_time() -> float | None:
    try:
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def _proc_start_matches(declared: Any, actual_ticks: int) -> bool:
    if isinstance(declared, bool) or not isinstance(declared, (int, float, str)):
        return False
    try:
        value = float(declared)
    except ValueError:
        return False
    if value == actual_ticks:
        return True
    # Tolerate an epoch (seconds or milliseconds) instead of raw ticks.
    boot = _boot_time()
    if boot is None:
        return False
    try:
        started = boot + actual_ticks / os.sysconf("SC_CLK_TCK")
    except (ValueError, OSError):
        return False
    return (
        abs(value - started) <= PROC_START_TOLERANCE_S
        or abs(value / 1000 - started) <= PROC_START_TOLERANCE_S
    )


def read_registry(sessions_dir: Path) -> dict[str, LiveSession] | None:
    """Map session id to its live process.

    ``None`` means the registry is missing or nothing in it could be parsed, so
    callers should fall back to file modification times.
    """
    try:
        entries = [p for p in sessions_dir.iterdir() if p.name.endswith(REGISTRY_SUFFIX)]
    except OSError:
        return None
    live: dict[str, LiveSession] = {}
    parsed_any = False
    for entry in entries:
        if not entry.stem.isdigit():
            continue
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        parsed_any = True
        pid = data.get("pid")
        session_id = data.get("sessionId")
        if isinstance(pid, bool) or not isinstance(pid, int):
            continue
        if not isinstance(session_id, str) or not session_id:
            continue
        if not pid_alive(pid):
            continue
        if PROC_FS:  # the start-tick identity check needs /proc; elsewhere the pid alone decides
            actual = read_proc_start(pid)
            if actual is None or not _proc_start_matches(data.get("procStart"), actual):
                continue
        if process_state(pid) in DEAD_STATES:
            continue
        kind = data.get("kind")
        cwd = data.get("cwd")
        status = data.get("status")
        live[session_id] = LiveSession(
            session_id=session_id,
            pid=pid,
            kind=kind if isinstance(kind, str) else None,
            cwd=cwd if isinstance(cwd, str) else None,
            status=status if isinstance(status, str) and status else None,
        )
    if entries and not parsed_any:
        return None
    return live


def modified_recently(path: Path, window_s: float, now: float | None = None) -> bool:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return False
    return (now if now is not None else time.time()) - mtime <= window_s
