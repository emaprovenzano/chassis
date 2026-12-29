"""Archive a finished spec and remove its worktrees, keeping its branch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import instructions
from ..core.discovery import state_dir_for
from ..core.worktrees import Worktree, list_worktrees, remove_worktree, repo_dir
from ..memory import specs
from ..memory.history import LOCK_FILE, exclusive
from .registry import RunRegistry
from .schemas import session_kind_of

ACTIVE_STATUSES = frozenset({"running", "waiting_approval", "idle"})
IN_USE = "in use by a session"
COULD_NOT_CHECK = "could not check the sessions"


def _matches(specs_dir: Path, spec_id: str) -> list[Path]:
    try:
        found = sorted(specs_dir.glob(f"{spec_id}*.md"))
    except OSError:
        return []
    return [f for f in found if not f.name[len(spec_id) :][:1].isdigit()]


def spec_info(meta: Path, spec_id: str, *, archived: bool = False) -> specs.SpecInfo | None:
    """The branch and repos of *spec_id*, or ``None`` when missing or unreadable."""
    if not specs.SPEC_ID.fullmatch(spec_id or ""):
        return None
    specs_dir = Path(meta) / "specs"
    files = _matches(specs_dir, spec_id)
    if archived and not files:
        try:
            months = sorted((specs_dir / specs.ARCHIVE).glob("*"))
        except OSError:
            months = []
        files = [f for month in months if month.is_dir() for f in _matches(month, spec_id)]
    main = next((f for f in files if not f.stem.endswith("-notes")), None)
    if main is None:
        return None
    try:
        return specs.parse_spec(main)
    except specs.SpecError:
        return None


def _in_use(runs_dir: Path, path: Path) -> str | None:
    """The reason to keep *path*, or ``None`` when no active worker uses it."""
    if not runs_dir.exists():
        return None
    try:
        runs = RunRegistry(runs_dir).list()
    except (OSError, ValueError):
        return COULD_NOT_CHECK
    try:
        target = Path(path).resolve()
    except (OSError, RuntimeError):
        return COULD_NOT_CHECK
    cwds: list[Path] = []
    for run in runs:
        if session_kind_of(run) != "worker":
            continue
        if run.effective_status not in ACTIVE_STATUSES:
            continue
        try:
            cwds.append(Path(run.cwd).resolve())
        except (OSError, RuntimeError):
            return COULD_NOT_CHECK
    for cwd in cwds:
        if cwd.is_relative_to(target) or target.is_relative_to(cwd):
            return IN_USE
    return None


def _matching(root: Path, meta: Path, info: specs.SpecInfo) -> list[Worktree]:
    worktrees_dir = instructions.worktrees_dir(root, meta)
    targets: dict[Path, str] = {}
    for repo in info.repos:
        try:
            targets[repo_dir(root, repo).resolve()] = repo
        except (OSError, RuntimeError):
            continue
    found: list[Worktree] = []
    for item in list_worktrees(root, worktrees_dir):
        if item.branch != info.branch:
            continue
        try:
            name = targets.get(item.repo_path.resolve())
        except (OSError, RuntimeError):
            continue
        if name is not None:
            found.append(Worktree(name, item.repo_path, item.path, item.branch))
    return found


def _remove_matching(
    root: Path, meta: Path, info: specs.SpecInfo, items: list[Worktree]
) -> list[dict[str, Any]]:
    worktrees_dir = instructions.worktrees_dir(root, meta)
    state_dir = state_dir_for(root, meta)
    answer: list[dict[str, Any]] = []
    for item in items:
        usage = _in_use(state_dir / "runs", item.path)
        if usage is not None:
            answer.append(
                {
                    "repo": item.repo,
                    "path": str(item.path),
                    "status": "kept",
                    "reason": usage,
                }
            )
            continue
        reason = remove_worktree(item, worktrees_dir)
        answer.append(
            {
                "repo": item.repo,
                "path": str(item.path),
                "status": "removed" if reason is None else "kept",
                "reason": reason,
            }
        )
    return answer


def finish_spec(root: Path, meta: Path, spec_id: str) -> dict[str, Any]:
    """Archive *spec_id*, then remove the worktrees of its branch and repos."""
    info = spec_info(meta, spec_id)
    state_dir = state_dir_for(root, meta)
    with exclusive(state_dir / LOCK_FILE):
        result: dict[str, Any] = dict(specs.archive(meta, spec_id))
    worktrees: list[dict[str, Any]] = []
    if info is not None:
        items = _matching(root, meta, info)
        worktrees = _remove_matching(root, meta, info, items)
    result["worktrees"] = worktrees
    return result


def remove_spec_worktrees(root: Path, meta: Path, spec_id: str) -> list[dict[str, Any]]:
    """Remove the worktrees of *spec_id* without archiving it."""
    info = spec_info(meta, spec_id, archived=True)
    if info is None:
        raise specs.SpecError(f"spec not found in specs/: {spec_id}")
    items = _matching(root, meta, info)
    return _remove_matching(root, meta, info, items)


__all__ = ["finish_spec", "remove_spec_worktrees", "spec_info"]
