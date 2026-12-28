"""Exit codes and small helpers shared by the commands."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ..core.config import Settings
from ..core.discovery import (
    DiscoveryError,
    discover_root,
    resolve_meta,
)
from ..projects.service import CopiedProject
from ..runs.registry import RunRegistry
from . import launcher

if TYPE_CHECKING:
    pass

#: 0 ok, 1 error, 2 usage or discovery, 3 the server is not running.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_NOT_RUNNING = 3

HOST = "127.0.0.1"
HOST_V6 = "::1"
LISTEN_BACKLOG = 2048


def short(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"…{text[-(limit - 1) :]}"


def duration(seconds: float) -> str:
    total = max(0, int(seconds))
    if total < 60:
        return f"{total}s"
    minutes = total // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h{minutes % 60:02d}m"
    return f"{hours // 24}d{hours % 24}h"


def ago(moment: float | None) -> str:
    if moment is None:
        return "-"
    import time as _time

    return f"{duration(_time.time() - moment)} ago"


def ask(prompt: str) -> str:
    """``input``; a prompt with no answer is a "no": on Windows stdin is a terminal for
    ``isatty()`` even when it is ``NUL``, so a script can reach a prompt nobody answers."""
    try:
        return input(prompt)
    except EOFError:
        print()
        return ""


def confirm(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    return ask(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def project_meta(root_flag: Path | None) -> Path | None:
    try:
        root = discover_root(root_flag)
    except DiscoveryError:
        return None
    return resolve_meta(root)


def project_registries(
    root_flag: Path | None, *, every: bool
) -> list[tuple[str, str, RunRegistry]]:
    """``(name, id, registry)`` for one project (``--root``/discovery) or all of them."""
    from ..runs.registry import RunRegistry

    try:
        current = discover_root(root_flag)
    except DiscoveryError:
        current = None
    entries = launcher.registry().list()
    if current is not None:
        known = any(entry.path.resolve() == current for entry in entries)
        if not known and (not every or root_flag is not None):
            # The folder we are in (or `--root`) is always part of what the command looks at.
            # A copy of a registered project is not a project of its own yet: `add` says so.
            with contextlib.suppress(CopiedProject):
                entries = [launcher.registry().add(current), *entries]
        elif not every:
            entries = [entry for entry in entries if entry.path.resolve() == current]
    elif not every:
        entries = []
    found: list[tuple[str, str, RunRegistry]] = []
    for entry in entries:
        if not entry.is_available():
            continue
        found.append((entry.name, entry.id, RunRegistry(Settings(root=entry.path).runs_dir)))
    return found
