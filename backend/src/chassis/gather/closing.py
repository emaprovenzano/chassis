"""Which specs are closed, and the ``Status:`` line a copied spec gets.

A spec is closed when it says ``Status: done``, or its id is in the subject of a merge commit of
the project's repos, or the todo lists it as done. The model cannot know this, so the rule here
overrides its role. The way it was found travels in the plan row's reason (``closed 2026-11-14
(merge 50e9956)``) and apply reads it back, so an edited plan stays the source of truth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..core.discovery import STATE_DIR_NAME
from ..core.gitutil import repo_dirs, run_git
from .scan import Source, last_change, source_text

ID = r"[A-Z]-\d+[a-z]?(?:-\d{3})?"
SPEC_ID_RE = re.compile(ID)
#: An id in a commit subject or todo line, not the start of a longer one (``S-00075-001``).
ID_IN_TEXT_RE = re.compile(rf"(?<![\w-])({ID})(?!\w|-\d)")
STATUS_DONE_RE = re.compile(r"^[-*\s]*Status:\s*done\b.*$", re.IGNORECASE | re.MULTILINE)
STATUS_LINE_RE = re.compile(r"^[-*\s]*Status:.*$", re.IGNORECASE | re.MULTILINE)
DAY_RE = re.compile(r"closed\s+(\d{4}-\d{2}-\d{2})")
MERGE_RE = re.compile(r"\(merge\s+([0-9a-f]{7,40})")
REASON_RE = re.compile(r"closed (\d{4}-\d{2}-\d{2})(?: \(merge ([0-9a-f]{7,40})\))?")
REPOS_RE = re.compile(r"^- Repos?:\s*(.+)$", re.MULTILINE)
REPO_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
DONE_WORDS_RE = re.compile(r"\[x\]|\bdone\b|\bclosed\b|✓|✔", re.IGNORECASE)
MAX_MERGES = 5000


@dataclass(frozen=True)
class Closing:
    day: str
    sha: str
    how: str

    @property
    def reason(self) -> str:
        return f"closed {self.day} ({'merge ' + self.sha if self.sha else self.how})"


def spec_id(name: str) -> str | None:
    found = SPEC_ID_RE.match(name)
    return found.group(0) if found else None


def merged_ids(repos: list[Path]) -> dict[str, tuple[str, str]]:
    """``{spec id: (short sha, day)}`` of the newest merge commit that names it, in any repo."""
    found: dict[str, tuple[str, str]] = {}
    for repo in repos:
        log = run_git(repo, "log", "--merges", f"-{MAX_MERGES}", "--format=%h\t%cs\t%s") or ""
        for line in log.splitlines():
            sha, _, rest = line.partition("\t")
            day, _, subject = rest.partition("\t")
            for ident in ID_IN_TEXT_RE.findall(subject):
                found.setdefault(ident, (sha, day))
    return found


def listed_done(todo: str) -> set[str]:
    """The spec ids on a todo line that says they are done."""
    return {
        ident
        for line in todo.splitlines()
        if DONE_WORDS_RE.search(line)
        for ident in ID_IN_TEXT_RE.findall(line)
    }


def _repos(root: Path, texts: list[str]) -> list[Path]:
    found = [d for _, d in repo_dirs(root)]
    for text in texts:
        for match in REPOS_RE.finditer(text):
            for name in re.split(r"[,\s]+", match.group(1)):
                if not REPO_NAME.fullmatch(name) or name in (".", ".."):
                    continue
                for base in (root, root.parent):
                    repo = base / name
                    if repo.is_symlink() or repo in found or not (repo / ".git").exists():
                        continue
                    if repo != root and (repo / STATE_DIR_NAME).exists():
                        continue  # another chassis project
                    found.append(repo)
    return found


def closings(sources: list[Source], root: Path, todo: str) -> dict[str, Closing]:
    """``{source label: Closing}`` for the sources that count as closed specs."""
    usable = [s for s in sources if not s.skipped and s.text is None]
    texts = {s.label: source_text(s) for s in usable}
    candidates = [
        s for s in usable if spec_id(s.path.name) or STATUS_DONE_RE.search(texts[s.label])
    ]
    if not candidates:
        return {}
    merged = merged_ids(_repos(root, [texts[s.label] for s in candidates]))
    done = listed_done(todo)
    found: dict[str, Closing] = {}
    for source in candidates:
        line = STATUS_DONE_RE.search(texts[source.label])
        ident = spec_id(source.path.name)
        if line:
            day = DAY_RE.search(line.group(0))
            sha = MERGE_RE.search(line.group(0))
            found[source.label] = Closing(
                day.group(1) if day else last_change(source.path).isoformat(),
                sha.group(1) if sha else "",
                "status done",
            )
        elif ident in merged:
            found[source.label] = Closing(merged[ident][1], merged[ident][0], "")
        elif ident in done:
            found[source.label] = Closing(
                last_change(source.path).isoformat(), "", "todo lists it done"
            )
    return found


def status_text(target: str, reason: str, source: Source) -> str:
    """``done — closed DAY (merge SHA)`` for a target in the archive, else ``open``."""
    if not target.startswith("specs/archive/"):
        return "open"
    found = REASON_RE.search(reason)
    day = found.group(1) if found else last_change(source.path).isoformat()
    sha = f" (merge {found.group(2)})" if found and found.group(2) else ""
    return f"done — closed {day}{sha}"


def with_status(text: str, status: str) -> str:
    """*text* with its ``- Status:`` line set to *status* (added under the title when missing)."""
    line = f"- Status: {status}"
    if STATUS_LINE_RE.search(text):
        return STATUS_LINE_RE.sub(lambda _m: line, text, count=1)
    lines = text.splitlines()
    at = next((i for i, row in enumerate(lines) if row.startswith("# ")), -1)
    rest = lines[at + 1 :]
    while rest and not rest[0].strip():
        rest.pop(0)
    glue = [""] if rest and not rest[0].startswith("- ") else []
    head = [*lines[: at + 1], ""] if at >= 0 else []
    return "\n".join([*head, line, *glue, *rest]) + "\n"
