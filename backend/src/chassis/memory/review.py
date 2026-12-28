"""Review of the staged notes: apply, edit then apply, reject, apply a session's notes.

Everything goes through the store, so the tag, schema and secret rules are the ones every write
meets. An applied note records who wrote it in the commit: the UI as the source (the store's own
trailers) and the note's source (``extraction/<session>``) as its origin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Protocol, cast

from .errors import StoreError
from .index import INDEX
from .parser import TAG_RE
from .repository import MemoryStore
from .todo import PATH as TODO
from .todo import TodoBoard, item_id

if TYPE_CHECKING:
    from pathlib import Path

    from .service import MemoryFiles, MemoryStack
    from .staging import StagingQueue

#: Where a fact goes when the note names no existing file.
INBOX = "_inbox/extraction.md"
ORIGIN = "Chassis-Origin"
_TAG_RE = re.compile(r"\s*(?:\(log:[^)]*\)|\[stated\]|\[accepted[^\]]*\])\s*$")
_MISSING = ("not_found", "bad_path", "not_markdown")
_INBOX_HEAD = (
    "---\nname: extraction inbox\ntype: project\n"
    "description: Facts extracted from sessions that fit no file yet; move them where they belong\n"
    "updated: {today}\n---\n"
)


class NotesStack(Protocol):
    """What applying notes needs; ``MemoryStack`` satisfies it unchanged."""

    @property
    def meta_dir(self) -> Path: ...

    @property
    def store(self) -> MemoryFiles: ...

    @property
    def staging(self) -> StagingQueue: ...


@dataclass(frozen=True)
class Notes:
    """The piece of a session a note is applied from: a memory and its queue."""

    meta_dir: Path
    store: MemoryFiles
    staging: StagingQueue


def actionable(note: dict[str, Any]) -> bool:
    """A note that can be applied or rejected: pending, or applied and then undone (re-opened)."""
    undone = note["status"] == "flushed" and note["reason"] == "undone"
    return bool(note["status"] == "pending" or undone)


def _note(stack: MemoryStack, note_id: int) -> dict[str, Any]:
    note = stack.staging.get(note_id)
    if note is None:
        raise StoreError("not_found")
    if not actionable(note):
        raise StoreError("not_pending")
    return note


def _existing(stack: NotesStack, target: str | None) -> tuple[str, str] | None:
    """``(path, version)`` of the file a note names, or ``None`` when there is none."""
    if not target:
        return None
    try:
        return target, stack.store.read(target)["version"]
    except StoreError as exc:
        if exc.code in _MISSING:
            return None
        raise


def _tagged(text: str) -> str:
    if TAG_RE.search(text):
        return text
    return f"{text.rstrip()} (log:{date.today().isoformat()})"


def _write(stack: MemoryStack, kind: str, text: str, target: str | None, origin: str) -> str | None:
    trailers = {ORIGIN: origin}
    store = stack.store
    wanted = store.normalize(target) if target else None
    if wanted == INDEX:
        wanted = INBOX
    if kind == "forget":
        found = _existing(stack, wanted)
        if found is None:
            raise StoreError("bad_target")
        result = store.apply("forget", found[0], {"line_match": text}, found[1], trailers=trailers)
        return result.get("sha")
    text = _tagged(text)
    if wanted == TODO:
        board = TodoBoard(store, None)
        if _todo_duplicate(board, text):
            raise StoreError("duplicate")
        result = board.add(
            item_id(text, _todo_ids(board).__contains__),
            text,
            priority=2,
            status="next",
            trailers=trailers,
        )
        return result.get("sha")
    found = _existing(stack, wanted)
    if found is not None:
        result = store.apply("append", found[0], {"line": text}, found[1], trailers=trailers)
        return result.get("sha")
    existing = _existing(stack, INBOX)
    if existing is not None:
        result = store.apply("append", INBOX, {"line": text}, existing[1], trailers=trailers)
        return result.get("sha")
    head = _INBOX_HEAD.format(today=date.today().isoformat())
    result = store.apply("write", INBOX, {"content": f"{head}- {text}\n"}, None, trailers=trailers)
    return result.get("sha")


def _auto_target(stack: NotesStack, note: dict[str, Any]) -> str | None:
    """Every note is written at once; the user reviews in the queue (Flushed) and
    undoes from History.

    A note with no target goes to the inbox file; a note naming an existing memory file
    (``context/...`` and ``todo.md`` included) goes there; any other target goes to the inbox.
    """
    target = note["target"]
    if not target:
        return INBOX
    target = stack.store.normalize(target)
    if target == INDEX:
        return INBOX
    if target == TODO:
        return TODO
    try:
        return target if _existing(stack, target) is not None else INBOX
    except StoreError:
        return INBOX


def _norm(text: str) -> str:
    """Case, spaces, the list dash and the trailing tag do not make two notes different."""
    return " ".join(_TAG_RE.sub("", text.strip().removeprefix("- ")).lower().split())


def _holds(stack: NotesStack, target: str, text: str, written: tuple[str, ...]) -> bool:
    """The note is already in its target file, or the session itself wrote it to the memory."""
    wanted = _norm(text)
    if any(_norm(line) == wanted for item in written for line in item.splitlines()):
        return True
    try:
        body = stack.store.read(target)["body"]
    except StoreError:
        return False
    return any(line.startswith("- ") and _norm(line) == wanted for line in body.splitlines())


def _todo_duplicate(board: TodoBoard, text: str) -> bool:
    wanted = _norm(text)
    return any(_norm(title) == wanted for title in board.titles())


def _todo_ids(board: TodoBoard) -> set[str]:
    listed = board.list(limit=10**6, done_limit=10**6)
    return {item["id"] for key in ("doing", "next", "done") for item in listed[key]}


def apply_extraction(
    stack: NotesStack,
    session_id: str,
    note_ids: list[int],
    provider: str = "",
    written: tuple[str, ...] = (),
    kind: str = "extraction",
) -> dict[str, Any]:
    """Apply what an extraction queued, in one commit, except the notes that need the user.

    The applied notes are marked ``flushed`` with reason ``auto`` and the commit's sha; the others
    stay pending, with their refusal code in ``errors`` when the store refused them. A note the
    target file already holds, or that *written* (what the session saved to the memory itself)
    holds, is rejected as a ``duplicate``. Returns
    ``{"applied": [ids], "queued": [ids], "duplicates": [ids], "errors": {id: code}}``.
    """
    notes = [n for n in map(stack.staging.get, note_ids) if n is not None and actionable(n)]
    items: list[tuple[str, str, str | None]] = []
    chosen: list[dict[str, Any]] = []
    todos: list[dict[str, Any]] = []
    forgets: list[tuple[dict[str, Any], str]] = []
    duplicates: list[int] = []
    for note in notes:
        target = _auto_target(stack, note)
        if target is None:
            continue
        if note["kind"] == "forget":
            forgets.append((note, target))
            continue
        if target == TODO:
            todos.append(note)
            continue
        if _holds(stack, target, note["text"], written):
            stack.staging.mark(note["id"], "rejected", "duplicate")
            duplicates.append(note["id"])
            continue
        head = _INBOX_HEAD.format(today=date.today().isoformat()) if target == INBOX else None
        items.append((target, _tagged(note["text"]), head))
        chosen.append(note)
    trailers = {
        "Chassis-Source": "session",
        "Chassis-Session": session_id,
        "Chassis-Kind": kind,
        "Chassis-Provider": provider,
        ORIGIN: f"{kind}/{session_id}",
    }
    codes, sha = stack.store.append_lines(items, trailers=trailers) if items else ([], None)
    applied_set: set[int] = set()
    errors: dict[int, str] = {}
    for note, code in zip(chosen, codes, strict=True):
        if code is None:
            stack.staging.mark(note["id"], "flushed", "auto", sha)
            applied_set.add(note["id"])
        else:
            errors[note["id"]] = code
    if todos:
        board = TodoBoard(cast(MemoryStore, stack.store), None)
        taken = _todo_ids(board)
        for note in todos:
            if _todo_duplicate(board, note["text"]):
                stack.staging.mark(note["id"], "rejected", "duplicate")
                duplicates.append(note["id"])
                continue
            new_id = item_id(note["text"], taken.__contains__)
            try:
                added = board.add(
                    new_id,
                    _tagged(note["text"]),
                    priority=2,
                    status="next",
                    trailers=trailers,
                )
            except StoreError as exc:
                errors[note["id"]] = exc.code
                continue
            taken.add(new_id)
            stack.staging.mark(note["id"], "flushed", "auto", added.get("sha"))
            applied_set.add(note["id"])
    rejected: set[int] = set()
    for note, target in forgets:
        found = _existing(stack, target)
        if found is None:
            stack.staging.mark(note["id"], "rejected", "no_match")
            rejected.add(note["id"])
            continue
        try:
            result = stack.store.apply(
                "forget",
                found[0],
                {"line_match": note["text"]},
                found[1],
                trailers=trailers,
            )
        except StoreError as exc:
            if exc.code == "not_found":
                stack.staging.mark(note["id"], "rejected", "no_match")
                rejected.add(note["id"])
            else:
                errors[note["id"]] = exc.code
            continue
        stack.staging.mark(note["id"], "flushed", "auto", result.get("sha"))
        applied_set.add(note["id"])
    applied = [n["id"] for n in notes if n["id"] in applied_set]
    left = [
        n["id"]
        for n in notes
        if n["id"] not in applied_set and n["id"] not in duplicates and n["id"] not in rejected
    ]
    return {"applied": applied, "queued": left, "duplicates": duplicates, "errors": errors}


def apply_note(
    stack: MemoryStack, note_id: int, text: str | None = None, target: str | None = None
) -> dict[str, Any]:
    """Write one note into the memory; *text* and *target* replace the note's own (edit first).

    A ``remember`` or ``update`` note is added as a line of its target file, or of the inbox file
    when it names none that exists; a ``forget`` note removes the one line its text matches.
    """
    note = _note(stack, note_id)
    new_text = text.strip() if text is not None and text.strip() else note["text"]
    new_target = (target.strip() or None) if target is not None else note["target"]
    sha = _write(stack, note["kind"], new_text, new_target, note["source"])
    stack.staging.mark(note_id, "flushed", None, sha)
    return {"id": note_id, "status": "flushed", "commit": sha}


def reject_note(stack: MemoryStack, note_id: int, reason: str | None = None) -> dict[str, Any]:
    _note(stack, note_id)
    stack.staging.mark(note_id, "rejected", (reason or "").strip() or None)
    return {"id": note_id, "status": "rejected"}


def apply_session(stack: MemoryStack, session_id: str) -> dict[str, Any]:
    """Apply every pending note of one session, oldest first; a refused note stays pending."""
    applied: list[int] = []
    failed: list[dict[str, Any]] = []
    for note in stack.staging.pending():
        if note["session_id"] != session_id:
            continue
        try:
            apply_note(stack, note["id"])
            applied.append(note["id"])
        except StoreError as exc:
            failed.append({"id": note["id"], "code": exc.code})
    return {"applied": applied, "failed": failed}


__all__ = [
    "INBOX",
    "actionable",
    "apply_extraction",
    "apply_note",
    "apply_session",
    "reject_note",
]
