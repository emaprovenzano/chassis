"""Per-project todo board kept in ``memory/todo.md`` (file is the source of truth).

Layout: ``## Doing`` and ``## Next`` hold ``- [P1] id text`` lines, ``## Done`` holds the latest
finished items newest first as ``- YYYY-MM-DD id text``. Every change goes through
``MemoryStore`` so it keeps provenance checks, the secret filter and one commit per change.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from .errors import StoreError
from .parser import TAG_RE
from .repos import repos_under
from .repository import MemoryStore

PATH = "todo.md"
STATUSES = ("doing", "next", "done")
DONE_KEEP = 10
DEFAULT_LIMIT = 5
SKELETON = (
    "---\nname: todo\ntype: project\n"
    "description: Open work, priorities and the latest finished items; read first for "
    '"what is next"\nupdated: {today}\n---\n## Doing\n\n## Next\n\n## Done\n'
)
ID_RE = re.compile(r"^[\w][\w.-]{0,39}$")
ACTIVE_RE = re.compile(r"^- \[P(?P<prio>[1-3])\] (?P<id>\S+) (?P<text>.+)$")
DONE_RE = re.compile(r"^- (?P<date>\d{4}-\d{2}-\d{2}) (?P<id>\S+) (?P<text>.+)$")
RUN_RE = re.compile(r"^[\w][\w.-]{0,63}$")
SEE_RE = re.compile(r"\s*See:\s*(?P<see>\S+)")
SESSIONS_RE = re.compile(r"\s*Sessions:\s*(?P<ids>[\w.-]+(?:,\s*[\w.-]+)*)")
RETRIES = 3


def _today() -> str:
    return date.today().isoformat()


def _plain(text: str) -> str:
    return TAG_RE.sub("", text).strip()


def _fields(text: str) -> dict[str, Any]:
    """Split a todo text into title, ``See:`` reference and ``Sessions:`` run ids."""
    plain = _plain(text)
    see = SEE_RE.search(plain)
    sessions = SESSIONS_RE.search(plain)
    title = SESSIONS_RE.sub("", SEE_RE.sub("", plain)).strip()
    return {
        "title": title,
        "see": see["see"] if see else "",
        "sessions": [i.strip() for i in sessions["ids"].split(",")] if sessions else [],
    }


def _with_session(line: str, run_id: str) -> str:
    """Add ``run_id`` to the ``Sessions:`` field, before the provenance tag."""
    tags = list(TAG_RE.finditer(line))
    body, tail = (line[: tags[-1].start()], line[tags[-1].start() :]) if tags else (line, "")
    body = body.rstrip()
    found = SESSIONS_RE.search(body)
    if found:
        ids = [i.strip() for i in found["ids"].split(",")]
        if run_id in ids:
            return line
        joined = ", ".join([*ids, run_id])
        body = f"{body[: found.start()]} Sessions: {joined}{body[found.end() :]}"
    else:
        body = f"{body} Sessions: {run_id}"
    return f"{body} {tail}".rstrip()


def item_id(text: str, taken: Callable[[str], bool]) -> str:
    """An id for a todo made from *text*: the first five words of the text without its tag,
    lowercase, only ``[a-z0-9]`` kept in each word, joined by ``-``, cut to 40 characters at a
    ``-``; ``note`` when nothing is left. When *taken* says it exists, ``-2`` … ``-9`` is added
    (cut first so the whole id stays within 40); after ``-9`` it raises StoreError("todo_exists").
    """
    words: list[str] = []
    for word in _plain(text).split()[:5]:
        kept = "".join(c for c in word.lower() if c.isascii() and (c.isalnum()))
        if kept:
            words.append(kept)
    slug = "-".join(words)
    if len(slug) > 40:
        slug = slug[:40].rsplit("-", 1)[0]
    if not slug:
        slug = "note"
    if not taken(slug):
        return slug
    for n in range(2, 10):
        suffix = f"-{n}"
        candidate = slug[: 40 - len(suffix)] + suffix
        if not taken(candidate):
            return candidate
    raise StoreError("todo_exists")


def _parse(body: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {"doing": [], "next": [], "done": []}
    section = ""
    for line in body.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if section in ("doing", "next"):
            m = ACTIVE_RE.match(line)
            if m:
                out[section].append(
                    {
                        "id": m["id"],
                        "priority": int(m["prio"]),
                        "text": _plain(m["text"]),
                        **_fields(m["text"]),
                    }
                )
        elif section == "done":
            m = DONE_RE.match(line)
            if m:
                out["done"].append(
                    {
                        "id": m["id"],
                        "date": m["date"],
                        "text": _plain(m["text"]),
                        **_fields(m["text"]),
                    }
                )
    return out


def _section_bounds(lines: list[str], name: str) -> tuple[int, int]:
    """Return (heading index, end of section); the heading is added when missing."""
    for i, line in enumerate(lines):
        if line.strip().lower() == f"## {name}".lower():
            end = i + 1
            while end < len(lines) and not lines[end].startswith("## "):
                end += 1
            return i, end
    if lines and lines[-1].strip():
        lines.append("")
    lines.extend([f"## {name}", ""])
    return len(lines) - 2, len(lines)


def _find(lines: list[str], item_id: str) -> tuple[int, str, str] | None:
    """Return (line index, section, line) of the active or done item with this id."""
    section = ""
    for i, line in enumerate(lines):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        elif section in ("doing", "next", "done"):
            m = (DONE_RE if section == "done" else ACTIVE_RE).match(line)
            if m and m["id"] == item_id:
                return i, section, line
    return None


def _insert(lines: list[str], section: str, line: str, *, top: bool = False) -> None:
    head, end = _section_bounds(lines, section.capitalize())
    if top:
        lines.insert(head + 1, line)
        return
    at = end
    while at > head + 1 and not lines[at - 1].strip():
        at -= 1
    lines.insert(at, line)


class TodoBoard:
    def __init__(self, store: MemoryStore, root: Path | None = None) -> None:
        self.store = store
        self.root = root

    def _load(self) -> tuple[str, str]:
        try:
            read = self.store.read(PATH)
        except StoreError as exc:
            if exc.code != "not_found":
                raise
            return "", SKELETON.format(today=_today())
        return read["version"], (self.store.memory_dir / PATH).read_text(encoding="utf-8")

    def _edit(self, change: Any, trailers: dict[str, str] | None = None) -> dict[str, Any]:
        """Read, apply ``change(lines)`` and write; retry when another writer got in between."""
        for _ in range(RETRIES):
            version, text = self._load()
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            result: dict[str, Any] = change(lines)
            try:
                written = self.store.write(
                    PATH, "\n".join(lines) + "\n", version or None, trailers=trailers
                )
            except StoreError as exc:
                if exc.code == "conflict":
                    continue
                raise
            return {**result, "sha": written.get("sha")}
        raise StoreError("conflict")

    def titles(self) -> list[str]:
        """The text of every doing, next and done item."""
        _, text = self._load()
        board = _parse(text)
        return [item["text"] for key in STATUSES for item in board[key]]

    def list(self, limit: int = DEFAULT_LIMIT, done_limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
        _, text = self._load()
        board = _parse(text)
        pending = sorted(board["next"], key=lambda item: item["priority"])
        return {
            "doing": sorted(board["doing"], key=lambda item: item["priority"]),
            "next": pending[: max(limit, 0)],
            "next_total": len(pending),
            "done": board["done"][: max(done_limit, 0)],
            "repos": repos_under(self.root or self.store.meta_dir.resolve().parent),
        }

    def add(
        self,
        item_id: str,
        text: str,
        priority: int = 2,
        status: str = "next",
        see: str = "",
        trailers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if (
            not ID_RE.match(item_id or "")
            or priority not in (1, 2, 3)
            or status not in STATUSES[:2]
        ):
            raise StoreError("bad_todo")
        text = " ".join((text or "").split())
        if not text:
            raise StoreError("bad_todo")
        if see:
            text = f"{text} See: {' '.join(see.split())}"
        if not TAG_RE.search(text):
            text = f"{text} (log:{_today()})"

        def change(lines: list[str]) -> dict[str, Any]:
            if _find(lines, item_id):
                raise StoreError("todo_exists")
            _insert(lines, status, f"- [P{priority}] {item_id} {text}")
            return {"id": item_id, "status": status, "priority": priority}

        return self._edit(change, trailers)

    def move(self, item_id: str, status: str) -> dict[str, Any]:
        if status not in STATUSES:
            raise StoreError("bad_todo")

        def change(lines: list[str]) -> dict[str, Any]:
            found = _find(lines, item_id)
            if not found:
                raise StoreError("todo_not_found")
            i, section, line = found
            if section == "done":
                raise StoreError("todo_done")
            if section == status:
                return {"id": item_id, "status": status}
            m = ACTIVE_RE.match(line)
            assert m is not None
            del lines[i]
            if status == "done":
                _insert(lines, "done", f"- {_today()} {item_id} {m['text']}", top=True)
                _trim_done(lines)
            else:
                _insert(lines, status, line)
            return {"id": item_id, "status": status}

        return self._edit(change)

    def add_session(self, item_id: str, run_id: str) -> dict[str, Any]:
        """Record a session started from the todo; the first one moves Next to Doing."""
        if not RUN_RE.match(run_id or ""):
            raise StoreError("bad_todo")

        def change(lines: list[str]) -> dict[str, Any]:
            found = _find(lines, item_id)
            if not found:
                raise StoreError("todo_not_found")
            i, section, line = found
            if section == "done":
                raise StoreError("todo_done")
            updated = _with_session(line, run_id)
            if section == "next":
                del lines[i]
                _insert(lines, "doing", updated)
            else:
                lines[i] = updated
            m = ACTIVE_RE.match(updated)
            assert m is not None
            return {"id": item_id, "status": "doing", **_fields(m["text"])}

        return self._edit(change)

    def prio(self, item_id: str, priority: int) -> dict[str, Any]:
        if priority not in (1, 2, 3):
            raise StoreError("bad_todo")

        def change(lines: list[str]) -> dict[str, Any]:
            found = _find(lines, item_id)
            if not found or found[1] == "done":
                raise StoreError("todo_not_found")
            lines[found[0]] = re.sub(r"^- \[P[1-3]\]", f"- [P{priority}]", found[2], count=1)
            return {"id": item_id, "priority": priority}

        return self._edit(change)


def _trim_done(lines: list[str]) -> None:
    head, end = _section_bounds(lines, "Done")
    kept = 0
    for i in range(head + 1, end):
        if DONE_RE.match(lines[i]):
            kept += 1
            if kept > DONE_KEEP:
                lines[i] = "\0"
    lines[:] = [ln for ln in lines if ln != "\0"]
