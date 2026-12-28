"""Writes outside the store (an editor, Bash, an agent without the guard) are committed, not lost.

``capture`` looks at the memory paths of a repo; what changed there without going through the
store becomes one commit, ``memory: external edit <files>``, with
``Chassis-Source: external/files``, so Undo can revert it. A file with something the secret
filter refuses is left uncommitted and reported.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..core.gitutil import GitFailed, git_checked, git_commit, run_git

EXTERNAL_SOURCE = "external/files"
SUBJECT = "external edit"
SHOWN_FILES = 3


@dataclass
class Captured:
    """What one check did: the files it committed (and the commit) and those it refused."""

    committed: list[str] = field(default_factory=list)
    sha: str | None = None
    refused: list[str] = field(default_factory=list)


def changed_paths(meta_dir: Path, specs: tuple[str, ...]) -> list[str]:
    """Repo-relative paths with uncommitted changes (new, edited, deleted) under *specs*."""
    out = run_git(meta_dir, "status", "--porcelain", "-z", "--untracked-files=all", "--", *specs)
    if not out:
        return []
    paths: list[str] = []
    entries = out.split("\0")
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":  # a rename lists the old name next
            index += 1
        name = entry[3:]
        base = name.rsplit("/", 1)[-1]
        if base.startswith(".mem-") and base.endswith(".tmp"):
            continue  # a write of the store in progress
        paths.append(name)
    return sorted(set(paths))


def _is_refused(meta_dir: Path, rel: str, is_secret: Callable[[str, str], bool]) -> bool:
    target = meta_dir / rel
    if not target.is_file():
        return False  # a deletion has no content to check
    new = target.read_text(encoding="utf-8", errors="replace")
    old = run_git(meta_dir, "show", f"HEAD:{rel}") or ""
    return is_secret(old, new)


def _subject(label: str, files: list[str], strip: str) -> str:
    names = [f[len(strip) :] if strip and f.startswith(strip) else f for f in files]
    shown = ", ".join(names[:SHOWN_FILES])
    more = f" (+{len(names) - SHOWN_FILES})" if len(names) > SHOWN_FILES else ""
    return f"{label}: {SUBJECT} {shown}{more}"


def capture(
    meta_dir: Path,
    specs: tuple[str, ...],
    *,
    label: str,
    strip: str,
    is_secret: Callable[[str, str], bool],
) -> Captured:
    """Commit the uncommitted changes under *specs*; the caller holds the memory lock."""
    result = Captured()
    if not (meta_dir / ".git").is_dir():
        return result
    wanted: list[str] = []
    for rel in changed_paths(meta_dir, specs):
        (result.refused if _is_refused(meta_dir, rel, is_secret) else wanted).append(rel)
    if not wanted:
        return result
    message = _subject(label, wanted, strip) + f"\n\nChassis-Source: {EXTERNAL_SOURCE}"
    try:
        git_checked(meta_dir, "add", "-A", "--", *wanted)
        git_commit(meta_dir, message, tuple(wanted))
    except GitFailed:
        return result  # nothing is lost: the files stay as they are, the next check tries again
    result.committed = wanted
    result.sha = (run_git(meta_dir, "rev-parse", "HEAD") or "").strip() or None
    return result
