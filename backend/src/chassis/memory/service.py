"""What the memory routes do: the project's memory files, their history and the staging queue."""

from __future__ import annotations

import builtins
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..files.paths import confine
from . import history as history_mod
from . import review
from .context import CONTEXT_DIR
from .errors import StoreError
from .external import EXTERNAL_SOURCE
from .groups import group_of
from .parser import parse_facts, split_frontmatter
from .repository import SEARCH_LIMIT, MemoryStore
from .staging import StagingQueue
from .todo import TodoBoard

log = logging.getLogger(__name__)
ALL = 500
EXTERNAL_WINDOW = 30
#: The chassis server itself (UI actions) as the author of a memory commit.
UI_TRAILERS = {"Chassis-Source": "ui"}
TODO_STATUS_CODES = {"todo_not_found": 404, "conflict": 409}


class NotFound(LookupError):
    """The file asked for is not in the memory folder."""


class NotAFile(ValueError):
    """The path asked for is a folder."""


class TodoUnreadable(RuntimeError):
    """The todo file or its store could not be read."""


class Rejected(Exception):
    """The memory refused an operation; ``code`` is short and machine-readable."""

    def __init__(self, error: StoreError) -> None:
        super().__init__(error.code)
        self.code = error.code
        self._payload = error.payload()

    def payload(self) -> dict[str, Any]:
        return self._payload


@dataclass(frozen=True)
class MemoryStack:
    """The pieces of one project's memory the routes work on."""

    meta_dir: Path
    memory_dir: Path
    store: MemoryStore
    staging: StagingQueue
    lock_path: Path
    board: TodoBoard

    @classmethod
    def create(cls, meta_dir: Path, staging_path: Path, root: Path | None) -> MemoryStack:
        staging = StagingQueue(staging_path)
        lock_path = staging.db_path.parent / history_mod.LOCK_FILE
        store = MemoryStore(meta_dir, lock_path, trailers=UI_TRAILERS)
        return cls(
            meta_dir=meta_dir,
            memory_dir=meta_dir / "memory",
            store=store,
            staging=staging,
            lock_path=lock_path,
            board=TodoBoard(store, root),
        )


def _aliases(value: Any) -> list[str]:
    if isinstance(value, list):
        return value
    return [value] if value else []


def _entry(file: Path, base: Path) -> dict[str, Any] | None:
    """The listing row of *file* (``base`` is what its path is relative to), if it belongs."""
    rel = file.relative_to(base).as_posix()
    group = group_of(rel)
    if group is None or not file.resolve().is_relative_to(base):
        return None
    meta, _, _ = split_frontmatter(file.read_text(encoding="utf-8", errors="replace"))
    return {
        "path": rel,
        "group": group,
        "name": meta.get("name") or file.stem,
        "description": meta.get("description", ""),
        "updated": meta.get("updated", ""),
        "aliases": _aliases(meta.get("aliases")),
        "size": file.stat().st_size,
    }


def external_view(store: MemoryStore) -> dict[str, Any]:
    """What changed outside chassis: edits already committed, files refused.

    ``edits`` are the latest ``external/files`` commits not yet undone; ``refused`` the files left
    uncommitted because the secret filter refused them. A check runs first.
    """
    held = store.capture_external()
    prefix = "" if store.scope == "user" else history_mod.MEMORY_PREFIX
    commits = history_mod.history(store.meta_dir, EXTERNAL_WINDOW, {}, prefix)
    strip = "memory/" if store.scope == "project" else ""
    return {
        "edits": [
            {k: c[k] for k in ("sha", "date", "files", "undoable")}
            for c in commits
            if c["source"] == EXTERNAL_SOURCE and not c["reverted_by"]
        ],
        "refused": [f[len(strip) :] if strip and f.startswith(strip) else f for f in held.refused],
    }


def listing(stack: MemoryStack) -> dict[str, Any]:
    """Every memory file and every ``context/`` file with its front matter."""
    stack.store.capture_external()  # an edit made outside chassis is committed before we list
    files: list[dict[str, Any]] = []
    if stack.memory_dir.is_dir():
        real = stack.memory_dir.resolve()
        files += [e for f in sorted(real.rglob("*.md")) if (e := _entry(f, real))]
    context = stack.meta_dir.resolve() / CONTEXT_DIR
    if context.is_dir():
        files += [
            e
            for f in sorted(context.rglob("*"))
            if f.is_file() and (e := _entry(f, stack.meta_dir.resolve()))
        ]
    return {"root": f"{stack.meta_dir.name}/memory", "files": files}


def file_view(stack: MemoryStack, path: str) -> dict[str, Any]:
    base = stack.meta_dir if path.startswith(CONTEXT_DIR + "/") else stack.memory_dir
    target = confine(base, path)
    if not target.exists():
        raise NotFound(path)
    if not target.is_file():
        raise NotAFile(path)
    text = target.read_text(encoding="utf-8", errors="replace")
    meta, body, first_line = split_frontmatter(text)
    return {
        "path": target.relative_to(base.resolve()).as_posix(),
        "frontmatter": meta,
        "body": body,
        "facts": parse_facts(body, first_line),
    }


def history(stack: MemoryStack, limit: int) -> list[dict[str, Any]]:
    """Commits touching the memory, each with the staging notes it applied."""
    commits = history_mod.history(stack.meta_dir, limit, {})
    try:
        notes = stack.staging.ids_by_commit([c["sha"] for c in commits])
    except Exception as exc:  # staging is optional for the history view
        log.warning("staging lookup failed: %s", type(exc).__name__)
        notes = {}
    for commit in commits:
        commit["notes"] = notes.get(commit["sha"], [])
    return commits


def undo(stack: MemoryStack, sha: str) -> dict[str, Any]:
    """Revert one memory commit; ``history_mod.UndoError`` says why it cannot."""
    stack.store.capture_external()
    result = history_mod.undo(stack.meta_dir, sha, stack.lock_path, reindex=stack.store.reindex)
    try:
        stack.staging.mark_undone(result["reverted"])
    except Exception as exc:
        log.warning("staging undo mark failed: %s", type(exc).__name__)
    return result


def todos(stack: MemoryStack, done_limit: int) -> dict[str, Any]:
    try:
        out = stack.board.list(limit=ALL, done_limit=done_limit)
    except (StoreError, OSError, sqlite3.Error) as exc:
        raise TodoUnreadable("todo_unreadable") from exc
    return {key: out[key] for key in ("doing", "next", "next_total", "done")}


def todo_board(
    meta_dir: Path, lock_path: Path, root: Path | None, *, limit: int, done_limit: int
) -> dict[str, Any]:
    """The todo board of a project, read straight from its meta folder."""
    return TodoBoard(MemoryStore(meta_dir, lock_path, trailers=UI_TRAILERS), root).list(
        limit=limit, done_limit=done_limit
    )


def staging_list(
    stack: MemoryStack, status: str | None, limit: int, before_id: int | None
) -> list[dict[str, Any]]:
    try:
        return stack.staging.list(status, limit, before_id)
    except StoreError as exc:
        raise Rejected(exc) from exc


def staging_add(stack: MemoryStack, text: str, kind: str, target: str | None) -> int:
    try:
        return stack.staging.add(text, kind, target, source="api")
    except StoreError as exc:
        raise Rejected(exc) from exc


def review_apply(
    stack: MemoryStack, note_id: int, text: str | None, target: str | None
) -> dict[str, Any]:
    """Write a staged note into the memory (edited first when *text*/*target* are given)."""
    try:
        return review.apply_note(stack, note_id, text, target)
    except StoreError as exc:
        raise Rejected(exc) from exc


def review_reject(stack: MemoryStack, note_id: int, reason: str | None) -> dict[str, Any]:
    try:
        return review.reject_note(stack, note_id, reason)
    except StoreError as exc:
        raise Rejected(exc) from exc


def review_session(stack: MemoryStack, session_id: str) -> dict[str, Any]:
    """Apply every pending note of one session; the ones the store refuses are listed."""
    return review.apply_session(stack, session_id)


def add_todo_session(stack: MemoryStack, item_id: str, run_id: str) -> dict[str, Any]:
    """Link a run to a todo; ``Rejected`` when the store refuses (its code maps to a status)."""
    try:
        return stack.board.add_session(item_id, run_id)
    except StoreError as exc:
        raise Rejected(exc) from exc


class MemoryFiles(Protocol):
    """What the tools use of a memory store."""

    def normalize(self, path: str) -> str: ...

    def list(self) -> builtins.list[dict[str, Any]]: ...

    def read(self, path: str) -> dict[str, Any]: ...

    def search(self, query: str, limit: int = ...) -> builtins.list[dict[str, Any]]: ...

    def apply(
        self,
        tool: str,
        path: str,
        args: dict[str, Any],
        version: str | None,
        *,
        confirmed: bool = False,
        trailers: dict[str, str] | None = None,
    ) -> dict[str, Any]: ...

    def append_lines(
        self,
        items: builtins.list[tuple[str, str, str | None]],
        *,
        trailers: dict[str, str] | None = None,
    ) -> tuple[builtins.list[str | None], str | None]: ...


def open_store(
    meta_dir: Path, lock_path: Path, root: Path | None, trailers: dict[str, str] | None = None
) -> tuple[MemoryFiles, TodoBoard]:
    """The versioned store of the memory folder under *meta_dir*, and its todo board."""
    store = MemoryStore(meta_dir, lock_path, trailers=trailers)
    return store, TodoBoard(store, root)


__all__ = [
    "SEARCH_LIMIT",
    "MemoryFiles",
    "NotAFile",
    "NotFound",
    "Rejected",
    "StoreError",
    "TodoUnreadable",
]
