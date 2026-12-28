"""``chassis memory check``: read-only list of files and lines that break the schemas or tags."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import schema
from .groups import group_of
from .parser import TAG_RE, split_frontmatter
from .repository import PROVENANCE_DIRS, PROVENANCE_FILES, SECRET_RE, USER_FILES

#: Said once per project whose ``project.md`` still has the sections of an older version; the
#: orchestrator moves them when asked (nothing is migrated by itself).
MORE_THAN_VISION = (
    "project.md holds more than the vision: ask the lead to move the components to "
    "context/architecture.md and the project conventions to context/conventions.md"
)


def _holds_more_than_the_vision(text: str) -> bool:
    _, body, _ = split_frontmatter(text)
    headings = {line[3:].strip() for line in body.splitlines() if line.startswith("## ")}
    return bool(headings - {"Purpose", "Scopo"})


def check_directory(memory_dir: Path, scope: str) -> list[dict[str, Any]]:
    """Violations in the memory files under *memory_dir*; nothing is changed."""
    found: list[dict[str, Any]] = []
    if not memory_dir.is_dir():
        return found
    real = memory_dir.resolve()
    for file in sorted(real.rglob("*.md")):
        rel = file.relative_to(real).as_posix()
        if ".git/" in file.as_posix() or group_of(rel) is None:
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        for problem in schema.violations(scope, rel, text):
            found.append(_item(scope, rel, None, problem))
        if scope == "project" and rel == "project.md" and _holds_more_than_the_vision(text):
            found.append(_item(scope, rel, None, MORE_THAN_VISION))
        if scope == "project" and rel in USER_FILES:
            # Personal facts belong to user memory, which has a fixed schema of its own.
            found.append(_item(scope, rel, None, "belongs to user memory (use the user scope)"))
            for problem in schema.violations("user", rel, text):
                found.append(_item(scope, rel, None, f"as a user file: {problem}"))
        found += _line_problems(scope, rel, text)
    return found


def _item(scope: str, rel: str, line: int | None, problem: str) -> dict[str, Any]:
    return {"scope": scope, "path": rel, "line": line, "problem": problem}


def _line_problems(scope: str, rel: str, text: str) -> list[dict[str, Any]]:
    _, body, first = split_frontmatter(text)
    tagged = rel in PROVENANCE_FILES or rel.split("/")[0] in PROVENANCE_DIRS
    out: list[dict[str, Any]] = []
    for offset, line in enumerate(body.splitlines()):
        number = first + offset
        if SECRET_RE.search(line):
            out.append(_item(scope, rel, number, "looks like a secret"))
        if tagged and line.startswith("- "):
            tags = len(TAG_RE.findall(line))
            if tags == 0:
                out.append(_item(scope, rel, number, "fact without a tag"))
            elif tags > 1:
                out.append(_item(scope, rel, number, "more than one tag"))
    return out
