"""``MEMORY.md`` rows kept true by the store.

The index is a table, one row per file: ``| [[stem]] `path` | description | updated |``. A new file
under ``memory/`` or ``context/`` gets a row, a write bumps the date of its row, a row whose file is
gone is dropped. Text outside the rows is never touched, and an index with no table is left alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath

INDEX = "MEMORY.md"
PATH_RE = re.compile(r"`([^`]+\.md)`")
LAST_CELL_RE = re.compile(r"\|[^|]*\|\s*$")


def row(path: str, description: str, updated: str) -> str:
    stem = PurePosixPath(path).stem
    plain = " ".join(description.replace("|", "/").split())
    return f"| [[{stem}]] `{path}` | {plain} | {updated} |"


def _path_of(line: str) -> str | None:
    if not line.startswith("|"):
        return None
    found = PATH_RE.search(line)
    return found.group(1) if found else None


def add_rows(text: str, rows: Iterable[tuple[str, str, str]]) -> str:
    """*text* with a row for each ``(path, description, updated)`` that has none yet."""
    lines = text.split("\n")
    have = {p for line in lines if (p := _path_of(line))}
    table = [i for i, line in enumerate(lines) if line.startswith("|")]
    wanted = [row(*r) for r in rows if r[0] not in have]
    if not table or not wanted:
        return text
    lines[table[-1] + 1 : table[-1] + 1] = wanted
    return "\n".join(lines)


def sync(
    text: str,
    entries: Iterable[dict[str, str]],
    exists: Callable[[str], bool],
    touched: str | None,
    updated: str,
) -> str:
    """The index after a write of *touched*: rows for new files, the date of the written one,
    no row for a file that is gone (*exists* says; paths outside the memory are left alone)."""
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        path = _path_of(line)
        if path is not None and not path.startswith(("..", "/")) and not exists(path):
            continue
        if path is not None and path == touched:
            line = LAST_CELL_RE.sub(f"| {updated} |", line)
        out.append(line)
    new = [(e["path"], e["description"], e["updated"] or updated) for e in entries]
    return add_rows("\n".join(out), [r for r in new if r[0] != INDEX])
