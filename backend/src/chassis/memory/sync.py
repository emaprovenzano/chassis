"""Memory sync: push a memory repo (the user's, or a project's meta) to its git remote.

A failed push is reported and never blocks a write: writes only commit locally. Before a push
(and when the server starts) the remote is fetched; a branch that is behind with a clean tree is
rebased onto it, a conflict aborts the rebase and is reported as "diverged". Nothing is
ever forced or dropped.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from ..core.gitutil import git_run, identity_args, run_git
from .history import exclusive

PUSH_TIMEOUT = 60
FETCH_TIMEOUT = 10
REBASE_TIMEOUT = 60
REMOTE = "origin"
LINKS_ERROR = "the memory on the remote has links to other files: not taken"
DIVERGED_ERROR = "memory diverged from the remote: resolve by hand"

#: What the last background or manual sync found, by repo: ``diverged`` (the two counts) and
#: ``auto_error`` (the last failed automatic push). Shown by the sync bar.
_state: dict[str, dict[str, Any]] = {}
_state_lock = threading.Lock()


def _key(directory: Path, remote: str) -> str:
    here = str(Path(directory).resolve())
    return here if remote == REMOTE else f"{here}@{remote}"


def note(directory: Path, remote: str = REMOTE, **values: Any) -> None:
    """Remember *values* about *directory*'s sync with *remote* (``None`` clears a key)."""
    with _state_lock:
        _state.setdefault(_key(directory, remote), {}).update(values)


def noted(directory: Path, remote: str = REMOTE) -> dict[str, Any]:
    with _state_lock:
        return dict(_state.get(_key(directory, remote), {}))


def is_repo(directory: Path) -> bool:
    return run_git(directory, "rev-parse", "--git-dir") is not None


def remote_url(directory: Path, remote: str = REMOTE) -> str:
    return (run_git(directory, "remote", "get-url", remote) or "").strip()


def set_remote(directory: Path, url: str, remote: str = REMOTE) -> None:
    """Point *remote* at *url*; an empty *url* removes it."""
    current = remote_url(directory, remote)
    if not url:
        if current:
            run_git(directory, "remote", "remove", remote)
        return
    if current:
        run_git(directory, "remote", "set-url", remote, url)
    else:
        run_git(directory, "remote", "add", remote, url)


def unpushed(directory: Path, remote: str = REMOTE, branch: str | None = None) -> int | None:
    """Commits not on the remote; None without a remote."""
    if not remote_url(directory, remote):
        return None
    upstream = _upstream(directory, remote, branch) if branch else "@{u}"
    if upstream is None:  # the remote has no such branch yet: everything is to send
        upstream = ""
    ahead = run_git(directory, "rev-list", "--count", f"{upstream}..HEAD") if upstream else None
    if ahead is not None and ahead.strip().isdigit():
        return int(ahead.strip())
    total = run_git(directory, "rev-list", "--count", "HEAD")  # never pushed
    return int(total.strip()) if total and total.strip().isdigit() else None


def status(directory: Path) -> dict[str, Any]:
    if not is_repo(directory):
        return {"repo": False, "remote": "", "unpushed": None}
    seen = noted(directory)
    return {
        "repo": True,
        "remote": remote_url(directory),
        "unpushed": unpushed(directory),
        "diverged": seen.get("diverged"),
        "auto_error": seen.get("auto_error"),
    }


def fetch(directory: Path, remote: str = REMOTE, branch: str | None = None) -> dict[str, Any]:
    """Fetch the remote (10 s) and count how far ahead and behind the branch is.

    The answer is what the settings page shows: ``ahead`` are the commits to send, ``behind`` the
    ones the remote has and this copy does not. A failure is reported, never raised.
    """
    if not remote_url(directory, remote):
        return {"ok": False, "error": "no remote", "ahead": None, "behind": None}
    try:
        result = git_run(
            directory, "fetch", remote, "--prune", timeout=FETCH_TIMEOUT, env=no_prompt_env()
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": type(exc).__name__, "ahead": None, "behind": None}
    if result.returncode != 0:
        return {
            "ok": False,
            "error": (result.stderr or "fetch failed").strip()[-300:],
            "ahead": None,
            "behind": None,
        }
    upstream = _upstream(directory, remote, branch) if branch else "@{u}"
    ahead = run_git(directory, "rev-list", "--count", f"{upstream}..HEAD") if upstream else None
    behind = run_git(directory, "rev-list", "--count", f"HEAD..{upstream}") if upstream else None
    return {
        "ok": True,
        "error": None,
        "ahead": int(ahead.strip()) if ahead and ahead.strip().isdigit() else None,
        "behind": int(behind.strip()) if behind and behind.strip().isdigit() else None,
    }


def _upstream(directory: Path, remote: str = REMOTE, branch: str | None = None) -> str | None:
    """The remote branch this branch follows: its upstream, else ``<remote>/<branch>`` if any.

    With *branch* (the backup repository) it is always ``<remote>/<branch>``: the local branch
    keeps following its own upstream.
    """
    if branch is None:
        found = (run_git(directory, "rev-parse", "--abbrev-ref", "@{u}") or "").strip()
        if found:
            return found
        branch = (run_git(directory, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
        if not branch or branch == "HEAD":
            return None
    candidate = f"{remote}/{branch}"
    ok = run_git(directory, "rev-parse", "--verify", "--quiet", f"refs/remotes/{candidate}")
    return candidate if ok else None


def has_links(directory: Path, ref: str) -> bool:
    """Whether the tree of *ref* holds a symlink or a submodule: files of a memory are plain ones, a
    link would make chassis read a folder outside it."""
    tree = run_git(directory, "ls-tree", "-r", "-z", ref)
    return tree is None or any(
        entry.startswith(("120000 ", "160000 ")) for entry in tree.split("\0")
    )


def _counts(directory: Path, upstream: str) -> tuple[int, int]:
    ahead = run_git(directory, "rev-list", "--count", f"{upstream}..HEAD") or "0"
    behind = run_git(directory, "rev-list", "--count", f"HEAD..{upstream}") or "0"
    return int(ahead.strip() or 0), int(behind.strip() or 0)


def _rebase(directory: Path, upstream: str) -> bool:
    """Rebase onto *upstream*; on a conflict abort it and change nothing. True when it applied."""
    try:
        result = git_run(
            directory,
            *identity_args(directory),
            "-c",
            "commit.gpgsign=false",
            "rebase",
            upstream,
            timeout=REBASE_TIMEOUT,
        )
        if result.returncode == 0:
            return True
        git_run(directory, "rebase", "--abort", timeout=REBASE_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            git_run(directory, "rebase", "--abort", timeout=REBASE_TIMEOUT)
    return False


def integrate(
    directory: Path,
    lock_path: Path | None = None,
    remote: str = REMOTE,
    branch: str | None = None,
) -> dict[str, Any]:
    """Fetch; when behind with a clean tree rebase onto the remote (markdown merges by line).

    ``state`` is ``none`` (no remote or branch to follow), ``current``, ``rebased``, ``dirty``
    (behind, but the tree has uncommitted changes: nothing touched), ``diverged`` (the rebase
    conflicted: aborted, nothing changed) or ``error`` (the fetch failed). Never raises.
    """
    fetched = fetch(directory, remote, branch)
    if not fetched["ok"]:
        return {"state": "none" if fetched["error"] == "no remote" else "error", **fetched}
    upstream = _upstream(directory, remote, branch)
    if upstream is None:
        return {"state": "none", **fetched}
    ahead, behind = _counts(directory, upstream)
    base = {"ok": True, "ahead": ahead, "behind": behind}
    if behind == 0:
        note(directory, remote, diverged=None)
        return {"state": "current", **base}
    if has_links(directory, upstream):
        return {"state": "error", **base, "ok": False, "error": LINKS_ERROR}
    with exclusive(lock_path) if lock_path else contextlib.nullcontext():
        dirty = run_git(directory, "status", "--porcelain", "--untracked-files=no")
        if dirty is None or dirty.strip():
            return {"state": "dirty", **base}
        if _rebase(directory, upstream):
            note(directory, remote, diverged=None)
            return {"state": "rebased", **base}
    note(directory, remote, diverged={"ahead": ahead, "behind": behind})
    return {"state": "diverged", **base}


def push(
    directory: Path,
    lock_path: Path | None = None,
    remote: str = REMOTE,
    branch: str | None = None,
) -> dict[str, Any]:
    """Integrate the remote, then ``git push -u origin HEAD``; nothing is raised, never forced.

    With *branch* (the backup repository) the push is ``HEAD:refs/heads/<branch>`` without ``-u``.
    """
    if not remote_url(directory, remote):
        return {"ok": False, "error": "no remote"}
    merged = integrate(directory, lock_path, remote, branch)
    if merged["state"] == "diverged":
        diverged = {"ahead": merged["ahead"], "behind": merged["behind"]}
        return {"ok": False, "error": DIVERGED_ERROR, "diverged": diverged}
    if merged.get("error") == LINKS_ERROR:
        return {"ok": False, "error": LINKS_ERROR}
    if merged["state"] == "dirty":
        return {"ok": False, "error": "behind the remote with uncommitted memory changes"}
    command = (
        ("push", remote, f"HEAD:refs/heads/{branch}") if branch else ("push", "-u", remote, "HEAD")
    )
    try:
        result = git_run(directory, *command, timeout=PUSH_TIMEOUT, env=no_prompt_env())
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": type(exc).__name__}
    if result.returncode != 0:
        return {"ok": False, "error": (result.stderr or "push failed").strip()[-300:]}
    return {"ok": True, "unpushed": unpushed(directory, remote, branch)}


def no_prompt_env() -> dict[str, str]:
    return {"GIT_TERMINAL_PROMPT": "0", **os.environ}
