"""Git state of the sibling repos of a project root, for the "where are we" answer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core.gitutil import default_branch, repo_dirs, run_git


def _count(directory: Path, *args: str) -> int | None:
    out = run_git(directory, *args)
    return len(out.split()) if out is not None else None


def repo_state(repo: Path, name: str | None = None) -> dict[str, Any]:
    """Branch, dirty files, commits ahead of upstream, branches not merged into the default."""
    branch = (run_git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    status = run_git(repo, "status", "--porcelain")
    upstream = run_git(repo, "rev-parse", "--abbrev-ref", "@{u}")
    ahead = run_git(repo, "rev-list", "--count", "@{u}..HEAD") if upstream else None
    unmerged = run_git(
        repo, "branch", "--no-merged", default_branch(repo), "--format=%(refname:short)"
    )
    return {
        "repo": name or repo.name,
        "branch": branch,
        "dirty": len(status.splitlines()) if status is not None else None,
        "unpushed": int(ahead) if ahead and ahead.strip().isdigit() else None,
        "upstream": bool(upstream),
        "unmerged": unmerged.split() if unmerged else [],
        "last": (run_git(repo, "log", "-1", "--format=%h %s") or "").strip(),
    }


def repos_under(root: Path) -> list[dict[str, Any]]:
    return [repo_state(directory, rel) for rel, directory in repo_dirs(root)]
