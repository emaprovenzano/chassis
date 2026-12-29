"""Linux inotify instances: how many are free, and the command that raises the limit."""

from __future__ import annotations

import os
import sys
from pathlib import Path

LIMIT_FILE = Path("/proc/sys/fs/inotify/max_user_instances")
PROC = Path("/proc")
LOW_FREE = 16
FIX = (
    "echo fs.inotify.max_user_instances=1024 | sudo tee /etc/sysctl.d/90-inotify.conf "
    "&& sudo sysctl --system"
)


def limit() -> int | None:
    """The user's inotify instance limit, or ``None`` off Linux or when it cannot be read."""
    if sys.platform != "linux":
        return None
    try:
        return int(LIMIT_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def used() -> int:
    """The user's processes' inotify instances, from their fd links in ``/proc``."""
    try:
        uid = os.getuid()
    except AttributeError:
        return 0
    count = 0
    try:
        pids = list(PROC.iterdir())
    except OSError:
        return 0
    for pid in pids:
        if not pid.name.isdigit():
            continue
        try:
            if pid.stat().st_uid != uid:
                continue
            for fd in (pid / "fd").iterdir():
                try:
                    if os.readlink(fd) == "anon_inode:inotify":
                        count += 1
                except OSError:
                    continue
        except OSError:
            continue
    return count


def row() -> tuple[str, str, str] | None:
    """One ``chassis doctor`` row: ok while enough instances are free, else a warning."""
    limit_value = limit()
    if limit_value is None:
        return None
    free = limit_value - used()
    if free >= LOW_FREE:
        return (
            "ok",
            "system",
            f"enough file watchers for the agents ({free} of {limit_value} free)",
        )
    return (
        "warn",
        "system",
        f"only {free} of {limit_value} instances free: agents can hang at start. "
        f"Raise the limit: {FIX}",
    )
