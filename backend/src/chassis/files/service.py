"""What the files routes do: the confined tree, git repo status and file content."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from ..core import safefs
from ..core.gitutil import EXCLUDED_DIRS, default_branch, git_run, repo_dirs, run_git
from .paths import confine

#: ``.chassis/`` is the project memory and is shown; its git data and the generated rules are not.
EXCLUDED = EXCLUDED_DIRS - {".chassis"}
HIDDEN_FILES = frozenset({".chassis/instructions.md"})
TEXT_LIMIT = 1024 * 1024
BINARY_SNIFF = 8192
DIFF_LIMIT = 1024 * 1024
PATH_LIMIT = 20000
REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@~^-]{0,200}$")


class FileError(Exception):
    """A refusal with the HTTP status the route answers with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def repo_status(directory: Path, rel: str) -> dict[str, Any] | None:
    branch = run_git(directory, "rev-parse", "--abbrev-ref", "HEAD")
    empty = branch is None
    if branch is None:
        # A repo just `git init`'d has no commit yet (HEAD is unborn), but the branch it will
        # commit to is known: show it and say there are no commits.
        branch = run_git(directory, "symbolic-ref", "--short", "HEAD")
        if branch is None:
            return None
    porcelain = run_git(directory, "status", "--porcelain")
    info: dict[str, Any] = {
        "path": rel,
        "branch": branch.strip(),
        "default_branch": default_branch(directory),
        "dirty": bool(porcelain and porcelain.strip()),
    }
    if empty:
        info["empty"] = True
    counts = run_git(directory, "rev-list", "--left-right", "--count", "@{u}...HEAD")
    if counts:
        behind, ahead = counts.split()
        info["ahead"] = int(ahead)
        info["behind"] = int(behind)
    return info


class Files:
    """The files of one project, confined to its root."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def rel_of(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path != self.root else ""

    def tree(self, path: str = "") -> dict[str, Any]:
        directory = confine(self.root, path)
        if not directory.exists():
            raise FileError(404, "not found")
        if not directory.is_dir():
            raise FileError(400, "not a directory")
        entries = [e for e in (self._entry(directory, c) for c in directory.iterdir()) if e]
        entries.sort(key=lambda e: (e["type"] != "dir", e["name"].lower()))
        return {"path": self.rel_of(directory), "entries": entries}

    def _entry(self, directory: Path, child: Path) -> dict[str, Any] | None:
        if child.name in EXCLUDED or self.rel_of(child) in HIDDEN_FILES:
            return None
        try:
            stat = child.stat()
        except OSError:
            return None
        is_dir = child.is_dir()
        entry: dict[str, Any] = {
            "name": child.name,
            "path": (directory / child.name).relative_to(self.root).as_posix(),
            "type": "dir" if is_dir else "file",
            "mtime": stat.st_mtime,
        }
        if not is_dir:
            entry["size"] = stat.st_size
        elif (child / ".git").exists():
            entry["repo"] = True
        return entry

    def paths(self) -> dict[str, Any]:
        """Regular files under the root, excluded directories pruned (``@`` suggestions)."""
        found: list[str] = []
        truncated = False
        for current, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED)
            base = Path(current)
            for name in sorted(files):
                if (base / name).is_symlink() or self.rel_of(base / name) in HIDDEN_FILES:
                    continue
                if len(found) >= PATH_LIMIT:
                    truncated = True
                    break
                found.append((base / name).relative_to(self.root).as_posix())
            if truncated:
                break
        return {"paths": found, "truncated": truncated}

    def repos(self) -> list[dict[str, Any]]:
        found = []
        for rel, directory in repo_dirs(self.root):
            info = repo_status(directory, rel)
            if info is not None:
                found.append(info)
        return found

    def describe(self, target: Path) -> dict[str, Any]:
        stat = target.stat()
        with target.open("rb") as handle:  # a huge file is hashed in pieces, never held whole
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
            handle.seek(0)
            data = handle.read(TEXT_LIMIT + 1)
        result: dict[str, Any] = {
            "path": self.rel_of(target),
            "size": stat.st_size,
            "mtime": stat.st_mtime,
            "sha256": digest,
            "truncated": False,
        }
        if b"\x00" in data[:BINARY_SNIFF]:
            result["encoding"] = "binary"
            return result
        result["encoding"] = "utf-8"
        result["truncated"] = len(data) > TEXT_LIMIT
        result["text"] = data[:TEXT_LIMIT].decode("utf-8", errors="replace")
        return result

    def existing_file(self, path: str) -> Path:
        target = confine(self.root, path)
        if not target.exists():
            raise FileError(404, "not found")
        if not target.is_file():
            raise FileError(400, "not a file")
        return target

    def content(self, path: str) -> dict[str, Any]:
        return self.describe(self.existing_file(path))

    def write_content(self, path: str, text: str, base_sha256: str) -> dict[str, Any]:
        target = self.existing_file(path)
        if (
            any(part in EXCLUDED for part in target.relative_to(self.root).parts)
            or self.rel_of(target) in HIDDEN_FILES
        ):
            raise FileError(403, "path is not editable")
        current = self.describe(target)
        if current["encoding"] == "binary" or current["truncated"]:
            raise FileError(400, "file is not editable text")
        if current["sha256"] != base_sha256:
            raise FileError(409, "file changed on disk")
        encoded = text.encode("utf-8")
        if len(encoded) > TEXT_LIMIT:
            raise FileError(413, "file too large")
        safefs.write_bytes(self.root, target, encoded, keep_mode=True)
        return self.describe(target)

    def repo_dir(self, repo: str) -> Path:
        directory = confine(self.root, repo)
        nested = directory != self.root and directory.parent != self.root
        if nested or not (directory / ".git").exists():
            raise FileError(404, "repo not found")
        return directory

    def branches(self, repo: str) -> dict[str, Any]:
        directory = self.repo_dir(repo)
        names = run_git(directory, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        current = run_git(directory, "rev-parse", "--abbrev-ref", "HEAD")
        return {
            "repo": repo,
            "current": (current or "").strip(),
            "branches": sorted((names or "").split()),
        }

    def diff(self, repo: str, base: str = "", head: str = "") -> dict[str, Any]:
        """``base...head`` when *head* is given, otherwise the working tree against HEAD.

        An empty *base* is the repo's default branch. The working tree also lists the untracked
        files git does not ignore, as added files.
        """
        directory = self.repo_dir(repo)
        base = base or default_branch(directory)
        spec = [f"{_checked_ref(base)}...{_checked_ref(head)}"] if head else ["HEAD"]
        text = run_git(directory, "diff", "--no-color", "--no-ext-diff", *spec, "--")
        stats = run_git(directory, "diff", "--numstat", *spec, "--")
        if text is None or stats is None:
            raise FileError(400, "git diff failed")
        files = [_numstat(line) for line in stats.splitlines()]
        if not head:
            for name in _untracked(directory):
                added_text, entry = _added_file(directory, name)
                text += added_text
                files.append(entry)
        return {
            "repo": repo,
            "base": base if head else "HEAD",
            "head": head or None,
            "diff": text[:DIFF_LIMIT],
            "truncated": len(text) > DIFF_LIMIT,
            "files": files,
        }


def _untracked(directory: Path) -> list[str]:
    listing = run_git(directory, "ls-files", "--others", "--exclude-standard", "-z")
    return [name for name in (listing or "").split("\0") if name]


def _added_file(directory: Path, name: str) -> tuple[str, dict[str, Any]]:
    """The diff text and the numstat entry of one untracked file, as if it were added.

    ``git diff --no-index`` exits 1 when the files differ, which is the normal case here.
    """
    args = ("diff", "--no-index", "--no-color", "--no-ext-diff")
    try:
        text = git_run(directory, *args, "--", os.devnull, name).stdout
        stat = git_run(directory, *args, "--numstat", "--", os.devnull, name).stdout
    except (OSError, subprocess.SubprocessError):
        return "", {"path": name, "added": None, "deleted": None}
    return text, {**_numstat(stat.strip()), "path": name}


def _numstat(line: str) -> dict[str, Any]:
    added, deleted, name = (line.split("\t", 2) + ["", "", ""])[:3]
    return {
        "path": name,
        "added": int(added) if added.isdigit() else None,
        "deleted": int(deleted) if deleted.isdigit() else None,
    }


def _checked_ref(ref: str) -> str:
    if not REF.fullmatch(ref) or ".." in ref:
        raise FileError(400, "invalid ref")
    return ref
