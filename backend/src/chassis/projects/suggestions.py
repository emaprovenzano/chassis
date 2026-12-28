"""Other projects: folders the user worked in with Claude Code (``~/.claude/projects``) that are
git repos (or hold some), leaving out chassis's own folders and temporary ``.tmp`` ones.

The folder names there encode the path lossily (``/`` and ``-`` both become ``-``), so the
real path is read from the ``cwd`` field of the newest transcript instead.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.gitutil import repo_dirs
from ..core.userdirs import chassis_dirs
from ..init import refusal
from .repository import ProjectRegistry

SCAN_LINES = 60
LIMIT = 5
TEMP_DIR_NAME = ".tmp"


def _cwd_of(transcript: Path) -> Path | None:
    try:
        with transcript.open(encoding="utf-8") as handle:
            for _, line in zip(range(SCAN_LINES), handle, strict=False):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                cwd = record.get("cwd") if isinstance(record, dict) else None
                if isinstance(cwd, str) and cwd:
                    return Path(cwd)
    except OSError:
        return None
    return None


def _is_project(folder: Path) -> bool:
    """A git repo top level or a folder holding some, outside chassis folders and ``.tmp``."""
    if TEMP_DIR_NAME in folder.parts:
        return False
    for own in chassis_dirs():
        if folder == own.resolve() or own.resolve() in folder.parents:
            return False
    return bool(repo_dirs(folder))


def suggest_paths(claude_dir: Path, registry: ProjectRegistry, limit: int = LIMIT) -> list[str]:
    """Other projects, newest activity first: not registered, not refused (:func:`_is_project`)."""
    root = Path(claude_dir) / "projects"
    try:
        folders = [d for d in root.iterdir() if d.is_dir()]
    except OSError:
        return []
    ranked: list[tuple[float, Path]] = []
    for folder in folders:
        try:
            newest = max(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, default=None)
        except OSError:
            continue
        if newest is None:
            continue
        cwd = _cwd_of(newest)
        if cwd is not None:
            ranked.append((newest.stat().st_mtime, cwd))
    known = {entry.path.resolve() for entry in registry.list()}
    found: list[str] = []
    for _, cwd in sorted(ranked, key=lambda item: item[0], reverse=True):
        try:
            resolved = cwd.resolve()
        except OSError:
            continue
        if (
            resolved.is_dir()
            and _is_project(resolved)
            and resolved not in known
            and refusal(resolved) is None
            and str(resolved) not in found
        ):
            found.append(str(resolved))
        if len(found) >= limit:
            break
    return found
