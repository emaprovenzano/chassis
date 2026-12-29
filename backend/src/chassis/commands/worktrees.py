"""``chassis worktrees``: the worktrees of a project, with their size and state."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from .. import instructions
from ..core import safefs
from ..core.discovery import NOT_A_PROJECT, DiscoveryError, discover_root, resolve_meta
from ..core.worktrees import list_worktrees, size_bytes
from ..memory import specs
from ..runs import spec_cleanup
from . import common, launcher, output


def _open_branches(meta: Path) -> set[str]:
    specs_dir = Path(meta) / "specs"
    try:
        files = sorted(specs_dir.glob("*.md"))
    except OSError:
        return set()
    branches: set[str] = set()
    for file in files:
        try:
            text = safefs.read_text(specs_dir, file, specs.MAX_SPEC_BYTES)
        except (OSError, ValueError):
            continue
        match = specs.BRANCH_RE.search(text)
        if match is not None:
            branches.add(match.group(1))
    return branches


def _projects(args: argparse.Namespace, *, every: bool) -> list[tuple[str, Path]]:
    if every:
        return [
            (entry.name, entry.path) for entry in launcher.registry().list() if entry.is_available()
        ]
    root = discover_root(args.root)
    meta = resolve_meta(root)
    if meta is None:
        raise DiscoveryError(NOT_A_PROJECT)
    entry = launcher.registry().find_by_path(root)
    return [(entry.name if entry is not None else root.name, root)]


def _rows(name: str, root: Path) -> list[dict[str, Any]]:
    meta = resolve_meta(root)
    if meta is None:
        return []
    worktrees_dir = instructions.worktrees_dir(root, meta)
    open_branches = _open_branches(meta)
    rows: list[dict[str, Any]] = []
    for item in list_worktrees(root, worktrees_dir):
        try:
            folder = item.path.resolve().relative_to(worktrees_dir.resolve()).as_posix()
        except (OSError, ValueError, RuntimeError):
            folder = item.path.name
        rows.append(
            {
                "project": name,
                "folder": folder,
                "branch": item.branch,
                "size": size_bytes(item.path),
                "state": "open" if item.branch in open_branches else "archived",
                "repo": item.repo,
                "path": str(item.path),
            }
        )
    return rows


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _list(args: argparse.Namespace) -> int:
    projects = _projects(args, every=bool(getattr(args, "all", False)))
    rows: list[dict[str, Any]] = []
    for name, root in projects:
        try:
            rows.extend(_rows(name, root))
        except DiscoveryError:
            continue
    if args.json:
        output.emit_json(rows)
        return common.EXIT_OK
    output.table(
        ("PROJECT", "FOLDER", "BRANCH", "SIZE", "STATE"),
        [
            (
                str(row["project"]),
                str(row["folder"]),
                str(row["branch"] or "-"),
                _human_size(int(row["size"])),
                str(row["state"]),
            )
            for row in rows
        ],
    )
    total = sum(int(row["size"]) for row in rows)
    output.emit([("ok", "worktrees", f"{len(rows)} worktree(s), {_human_size(total)} total")])
    return common.EXIT_OK


def _remove(args: argparse.Namespace) -> int:
    root = discover_root(args.root)
    meta = resolve_meta(root)
    if meta is None:
        raise DiscoveryError(NOT_A_PROJECT)
    try:
        results = spec_cleanup.remove_spec_worktrees(root, meta, args.id)
    except specs.SpecError as exc:
        output.emit([("error", "worktrees", str(exc))])
        return common.EXIT_ERROR
    rows: list[tuple[str, str, str]] = []
    kept = 0
    for item in results:
        if item["status"] == "removed":
            rows.append(("ok", "worktrees", f"worktree removed: {item['path']}"))
        else:
            kept += 1
            rows.append(("warn", "worktrees", f"worktree kept: {item['path']} ({item['reason']})"))
    if not rows:
        rows = [("ok", "worktrees", f"no worktrees for {args.id}")]
    output.emit(rows)
    return common.EXIT_ERROR if kept else common.EXIT_OK


def run(args: argparse.Namespace) -> int:
    if getattr(args, "action", None) == "remove":
        return _remove(args)
    return _list(args)
