"""Git worktrees of a project: list, size and safe removal."""

from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import safefs
from .gitutil import git_run, repo_dirs, run_git

REMOVE_TIMEOUT_S = 300.0
REASON_MAX = 200


@dataclass(frozen=True)
class Worktree:
    repo: str
    repo_path: Path
    path: Path
    branch: str | None


def repo_dir(root: Path, repo: str) -> Path:
    """The checkout folder of *repo* under *root*: the root itself for "." or its own name."""
    base = Path(root)
    name = str(repo).strip()
    if name in ("", ".") or name == base.name:
        return base
    return base / repo


def _listed(repo: Path) -> list[tuple[Path, str | None]]:
    listed = run_git(repo, "worktree", "list", "--porcelain")
    if listed is None:
        return []
    found: list[tuple[Path, str | None]] = []
    path: Path | None = None
    branch: str | None = None
    for line in listed.splitlines():
        if line.startswith("worktree "):
            if path is not None:
                found.append((path, branch))
            path = Path(line.removeprefix("worktree "))
            branch = None
        elif line == "detached":
            branch = None
        elif line.startswith("branch "):
            ref = line.removeprefix("branch ")
            branch = ref.removeprefix("refs/heads/")
    if path is not None:
        found.append((path, branch))
    return found


def worktree_on(repo: Path, branch: str) -> Path | None:
    """The checkout of *repo* (main folder or a worktree) that is on *branch*, if any."""
    for path, found in _listed(repo):
        if found == branch:
            return path
    return None


def _strictly_inside(path: Path, folder: Path) -> bool:
    """D5: after resolving links, *path* is below *folder* and is not *folder* itself."""
    try:
        target = Path(path).resolve()
        base = Path(folder).resolve()
    except (OSError, RuntimeError):
        return False
    return target != base and target.is_relative_to(base)


def list_worktrees(root: Path, worktrees_dir: Path) -> list[Worktree]:
    """The worktrees of every repo of *root* that live strictly inside *worktrees_dir*."""
    found: list[Worktree] = []
    for repo, repo_path in repo_dirs(Path(root)):
        for path, branch in _listed(repo_path):
            if _strictly_inside(path, worktrees_dir):
                found.append(Worktree(repo, repo_path, path, branch))
    return found


def _first_line(text: str) -> str:
    lines = (text or "").strip().splitlines()
    return lines[0][:REASON_MAX] if lines else ""


def remove_worktree(item: Worktree, worktrees_dir: Path) -> str | None:
    """Remove one worktree without *--force*; ``None`` when removed, else the reason."""
    if not _strictly_inside(item.path, worktrees_dir):
        return "outside the project's worktrees folder"
    try:
        result = git_run(
            item.repo_path,
            "worktree",
            "remove",
            str(item.path),
            timeout=REMOVE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return "timed out"
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)[:REASON_MAX] or type(exc).__name__
    if result.returncode != 0:
        return _first_line(result.stderr) or f"git worktree remove failed ({result.returncode})"
    parent = item.path.parent
    try:
        if parent.resolve() != Path(worktrees_dir).resolve():
            safefs.rmdir(worktrees_dir, parent)
    except OSError:
        pass
    return None


def size_bytes(path: Path) -> int:
    """Disk size of *path*: blocks where available, files not followed; unreadable skipped."""
    total = 0

    def visit(current: Path) -> None:
        nonlocal total
        try:
            info = os.lstat(current)
        except OSError:
            return
        if stat.S_ISLNK(info.st_mode):
            return
        blocks = getattr(info, "st_blocks", None)
        total += int(blocks) * 512 if blocks is not None else int(info.st_size)
        if not stat.S_ISDIR(info.st_mode):
            return
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    visit(Path(entry.path))
        except OSError:
            return

    visit(Path(path))
    return total


__all__ = [
    "Worktree",
    "list_worktrees",
    "remove_worktree",
    "repo_dir",
    "size_bytes",
    "worktree_on",
]
