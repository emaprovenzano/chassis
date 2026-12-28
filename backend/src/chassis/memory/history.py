"""Memory history: enriched git log of ``memory/`` and undo (``git revert``) of one commit."""

from __future__ import annotations

import re
import subprocess
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.filelock import file_lock
from ..core.gitutil import git_run, identity_args, run_git

SHA_RE = re.compile(r"[0-9a-fA-F]{4,40}")
REVERTS_RE = re.compile(r"^This reverts commit ([0-9a-f]{40})\.?\s*$", re.MULTILINE)
#: Where the project's memory commits sit in the meta repo (``context/`` goes through the store).
Prefix = str | tuple[str, ...]
MEMORY_PREFIX = ("memory/", "context/")
TRAILER_RE = re.compile(r"^Chassis-(Source|Session|Kind|Provider|Origin): (.+?)\s*$", re.MULTILINE)
LOCK_FILE = "memory.lock"
REVERT_TIMEOUT = 30

_write_lock = threading.Lock()


class UndoError(Exception):
    """A rejected undo; ``status`` is the HTTP status, ``code`` machine-readable."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail


def source_of(body: str) -> dict[str, str | None]:
    """Who made a memory commit, from its ``Chassis-*`` trailers.

    ``source`` is ``ui``, ``external/<harness>``, ``external/files`` or ``session`` (a chassis
    session, with its id, kind and provider); ``None`` for a commit without trailers. ``origin`` is
    where an applied staging note came from (``extraction/<session id>``).
    """
    found = dict(TRAILER_RE.findall(body))
    session = found.get("Session")
    return {
        "source": found.get("Source") or ("session" if session else None),
        "session": session,
        "kind": found.get("Kind"),
        "provider": found.get("Provider"),
        "origin": found.get("Origin"),
    }


@dataclass
class Commit:
    sha: str
    parents: list[str]
    date: str
    subject: str
    body: str
    files: list[str]  # every path the commit touches (not only memory/)

    @property
    def reverts(self) -> str | None:
        if not self.subject.startswith('Revert "'):
            return None
        match = REVERTS_RE.search(self.body)
        return match.group(1) if match else None


def _git(
    meta_dir: Path, *args: str, timeout: int = REVERT_TIMEOUT
) -> subprocess.CompletedProcess[str]:
    return git_run(meta_dir, *args, timeout=timeout)


def _parse(out: str) -> list[Commit]:
    commits: list[Commit] = []
    for block in out.split("\x1e"):
        if not block.strip():
            continue
        header, _, names = block.partition("\x1d")
        sha, parents, date, subject, body = header.strip("\n").split("\x1f", 4)
        files = [n for n in names.splitlines() if n.strip()]
        commits.append(Commit(sha, parents.split(), date, subject, body, files))
    return commits


FORMAT = "--pretty=format:%x1e%H%x1f%P%x1f%aI%x1f%s%x1f%b%x1d"


def _log(meta_dir: Path, *args: str) -> list[Commit] | None:
    out = run_git(meta_dir, "log", FORMAT, *args)
    return None if out is None else _parse(out)


def _specs(prefix: Prefix) -> tuple[str, ...]:
    """The git pathspecs of a prefix (``""`` is the whole repo)."""
    return (prefix or ".",) if isinstance(prefix, str) else prefix


def _revert_map(meta_dir: Path, prefix: Prefix = MEMORY_PREFIX) -> dict[str, str]:
    """Map reverted sha -> sha of the (latest) commit that reverts it."""
    found = _log(meta_dir, "--grep=^This reverts commit ", "--", *_specs(prefix)) or []
    mapping: dict[str, str] = {}
    for commit in found:  # newest first
        target = commit.reverts
        if target and target not in mapping:
            mapping[target] = commit.sha
    return mapping


def _undoable(commit: Commit, prefix: Prefix = MEMORY_PREFIX) -> bool:
    return (
        len(commit.parents) == 1
        and commit.reverts is None
        and not commit.subject.startswith('Revert "')
        and bool(commit.files)
        and all(f.startswith(prefix) for f in commit.files)
    )


def _with_files(meta_dir: Path, commits: list[Commit]) -> None:
    """Fill ``files`` with every touched path (one git process for all commits)."""
    if not commits:
        return
    out = run_git(
        meta_dir,
        "log",
        "--no-walk=unsorted",
        "--name-only",
        "--pretty=format:%x1e%H%x1d",
        *[c.sha for c in commits],
        "--",
    )
    by_sha = {c.sha: c for c in commits}
    for block in (out or "").split("\x1e"):
        sha, _, names = block.partition("\x1d")
        if sha.strip() in by_sha:
            by_sha[sha.strip()].files = [n for n in names.splitlines() if n.strip()]


def history(
    meta_dir: Path, limit: int, notes_by_sha: dict[str, list[int]], prefix: Prefix = MEMORY_PREFIX
) -> list[dict[str, Any]]:
    commits = _log(meta_dir, f"-n{limit}", "--", *_specs(prefix))
    if not commits:
        return []
    _with_files(meta_dir, commits)
    reverted = _revert_map(meta_dir, prefix)
    return [
        {
            "sha": c.sha,
            "date": c.date,
            "subject": c.subject,
            "files": [f for f in c.files if f.startswith(prefix)],
            "undoable": _undoable(c, prefix) and c.sha not in reverted,
            "reverted_by": reverted.get(c.sha),
            "notes": notes_by_sha.get(c.sha, []),
            **source_of(c.body),
        }
        for c in commits
    ]


@contextmanager
def exclusive(lock_path: Path) -> Iterator[None]:
    """Thread lock plus cross-process file lock (shared by writes and undo)."""
    with _write_lock, file_lock(lock_path):
        yield


def _resolve(meta_dir: Path, sha: str) -> str:
    if not SHA_RE.fullmatch(sha):
        raise UndoError(400, "bad_sha", "malformed sha")
    try:
        parsed = _git(meta_dir, "rev-parse", "--verify", "--end-of-options", f"{sha}^{{commit}}")
        full = parsed.stdout.strip()
        if parsed.returncode != 0 or not SHA_RE.fullmatch(full):
            raise UndoError(400, "bad_sha", "unknown commit")
        ancestor = _git(meta_dir, "merge-base", "--is-ancestor", full, "HEAD")
    except (OSError, subprocess.SubprocessError) as exc:
        raise UndoError(400, "bad_sha", "git unavailable") from exc
    if ancestor.returncode != 0:
        raise UndoError(400, "bad_sha", "commit is not on the current branch")
    return full


def undo(
    meta_dir: Path,
    sha: str,
    lock_path: Path,
    prefix: Prefix = MEMORY_PREFIX,
    reindex: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Revert one memory commit; returns ``{sha, reverted, files}`` or raises ``UndoError``."""
    full = _resolve(meta_dir, sha)
    with exclusive(lock_path):
        commits = _log(meta_dir, "-n1", full, "--")
        if not commits:
            raise UndoError(400, "bad_sha", "unknown commit")
        commit = commits[0]
        _with_files(meta_dir, [commit])
        if not _undoable(commit, prefix):
            raise UndoError(
                409, "not_undoable", "only single non-revert memory commits can be undone"
            )
        if full in _revert_map(meta_dir, prefix):
            raise UndoError(409, "already_reverted", "commit was already reverted")
        try:
            dirty = _git(
                meta_dir, "status", "--porcelain", "--untracked-files=no", "--", *commit.files
            )
            staged = _git(meta_dir, "diff", "--cached", "--quiet")
            if dirty.returncode != 0 or dirty.stdout.strip() or staged.returncode != 0:
                raise UndoError(409, "dirty", "working tree has uncommitted changes")
            identity = identity_args(meta_dir)
            result = _git(
                meta_dir,
                *identity,
                "-c",
                "commit.gpgsign=false",
                "revert",
                "--no-commit",
                full,
            )
            if result.returncode != 0:
                diff = _git(meta_dir, "diff", "--name-only", "--diff-filter=U")
                conflicted = [line.strip() for line in diff.stdout.splitlines() if line.strip()]
                if conflicted and all(f == "memory/MEMORY.md" for f in conflicted):
                    _git(meta_dir, "checkout", "--ours", "--", "memory/MEMORY.md")
                    _git(meta_dir, "add", "--", "memory/MEMORY.md")
                else:
                    _git(meta_dir, "revert", "--abort")
                    detail = (
                        f"a later change touches the same lines of {', '.join(conflicted)}"
                        if conflicted
                        else "revert does not apply cleanly"
                    )
                    raise UndoError(409, "conflict", detail)
            if reindex is not None:
                reindex()
                if (meta_dir / "memory/MEMORY.md").is_file():
                    _git(meta_dir, "add", "--", "memory/MEMORY.md")
            committed = _git(
                meta_dir,
                *identity,
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-m",
                f'Revert "{commit.subject}"',
                "-m",
                f"This reverts commit {full}.",
            )
            if committed.returncode != 0:
                _git(meta_dir, "revert", "--abort")
                raise UndoError(409, "conflict", "revert does not apply cleanly")
            head = _git(meta_dir, "rev-parse", "HEAD").stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            with suppress(OSError, subprocess.SubprocessError):
                _git(meta_dir, "revert", "--abort")
            raise UndoError(409, "conflict", "git failed") from exc
        files = _log(meta_dir, "-n1", head, "--")
        if files:
            _with_files(meta_dir, files)
        return {"sha": head, "reverted": full, "files": files[0].files if files else []}
