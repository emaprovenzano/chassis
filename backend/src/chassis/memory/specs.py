"""Task specs on disk: read the ``- Branch:`` and ``- Repos:`` lines of one.

Nothing in chassis writes a spec any more: the agent writes it with its own tools
when the user asks for isolation, following the branch procedure in its instructions. What stays
here is what the checkpoint gate needs: the repos and the branch of the spec a worker points at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..core import safefs
from ..core.gitutil import git_checked, git_commit, run_git
from ..core.pathutil import PathError, confine

BRANCH_RE = re.compile(r"^- Branch:\s*(\S+)", re.MULTILINE)
REPOS_RE = re.compile(r"^- Repos?:\s*(.+)$", re.MULTILINE)
REPO_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
#: New specs are ``S-NNNNN``; any letter and number is valid for archive, list and checkpoint.
SPEC_ID = re.compile(r"^([A-Z]-\d+)$")
SPEC_ROW_ID = re.compile(r"^([A-Z]-\d+)[\w-]*$")
ARCHIVE = "archive"
MAX_SPEC_BYTES = 1024 * 1024
ARCHIVE_INDEX = "INDEX.md"


class SpecError(ValueError):
    """The spec is missing or malformed; the message is safe to show."""


@dataclass(frozen=True)
class SpecInfo:
    path: Path
    branch: str
    repos: tuple[str, ...]
    title: str
    heading: str


def parse_spec(path: Path) -> SpecInfo:
    """Read a spec: branch, repos and title, with clear errors."""
    try:
        text = safefs.read_text(Path(path).parent, Path(path), MAX_SPEC_BYTES)
    except OSError:
        raise SpecError(f"spec not found, or not a readable file: {path}") from None
    branch_match = BRANCH_RE.search(text)
    if branch_match is None:
        raise SpecError("no '- Branch:' line in the spec")
    repos_match = REPOS_RE.search(text)
    if repos_match is None:
        raise SpecError("no '- Repos:' line in the spec")
    raw_repos = re.split(r"[,\s]+", repos_match.group(1))
    repos = tuple(item.strip().strip(",") for item in raw_repos if item.strip().strip(","))
    if not repos:
        raise SpecError("'- Repos:' names no repository")
    for repo in repos:
        if not REPO_NAME.fullmatch(repo):
            raise SpecError(f"invalid repo name in '- Repos:': {repo!r}")
    title = title_of(text, Path(path).stem)
    heading = heading_of(text, Path(path).stem)
    return SpecInfo(
        path=Path(path),
        branch=branch_match.group(1),
        repos=repos,
        title=title,
        heading=heading,
    )


def title_of(text: str, fallback: str) -> str:
    """The title from a ``# S-00042 — …`` heading, else the file name."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            return heading.split("—", 1)[-1].strip() or fallback
    return fallback


def heading_of(text: str, fallback: str) -> str:
    """The ``# `` heading line as written, else the file name."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                return heading
    return fallback


def _files_of(specs_dir: Path, spec_id: str) -> list[Path]:
    """``S-00070.md`` and every file of that task (``S-00070-notes.md``), not ``S-000700.md``."""
    return sorted(
        f for f in specs_dir.glob(f"{spec_id}*.md") if not f.name[len(spec_id) :][:1].isdigit()
    )


@dataclass(frozen=True)
class SpecRow:
    """One row of ``specs/INDEX.md``: what the Memory modal lists."""

    id: str
    title: str
    status: str
    file: str


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _cell(cells: list[str], columns: dict[str, int], key: str) -> str:
    at = columns.get(key)
    return cells[at].strip("`").strip() if at is not None and at < len(cells) else ""


def list_specs(meta_dir: Path) -> list[SpecRow]:
    """The specs of ``specs/INDEX.md``, each once, in the order of the file; none without an index.

    A row is a table line whose first cell is a spec id (``S-00045``, ``S-00045-006``); the columns
    are found by their header (``Spec``, ``Title``, ``Status``, ``File`` or ``Where``), so the
    "Open" and "All specs" tables of the index both read. The first row of an id wins.
    """
    try:
        text = confine(Path(meta_dir), "specs/INDEX.md").read_text(encoding="utf-8")
    except (OSError, PathError):
        return []
    rows: dict[str, SpecRow] = {}
    columns: dict[str, int] = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            columns = {}
            continue
        cells = _cells(line)
        names = [cell.lower() for cell in cells]
        if "spec" in names and "title" in names:
            columns = {
                key: names.index(name)
                for key, name in (
                    ("id", "spec"),
                    ("title", "title"),
                    ("status", "status"),
                    ("file", "file" if "file" in names else "where"),
                )
                if name in names
            }
            continue
        if not columns or not SPEC_ROW_ID.fullmatch(cells[0]):
            continue

        rows.setdefault(
            cells[0],
            SpecRow(
                cells[0],
                _cell(cells, columns, "title"),
                _cell(cells, columns, "status"),
                _cell(cells, columns, "file"),
            ),
        )
    return list(rows.values())


def next_number(meta_dir: Path) -> str:
    """The next free ``S-NNNNN``: open and archived specs both count (old ``T-`` ones do not)."""
    specs_dir = Path(meta_dir) / "specs"
    found = [
        int(m.group(1))
        for f in [*specs_dir.glob("S-*.md"), *specs_dir.glob(f"{ARCHIVE}/*/S-*.md")]
        if (m := re.match(r"S-(\d{5})", f.name))
    ]
    return f"S-{max(found, default=0) + 1:05d}"


def archive(meta_dir: Path, spec_id: str) -> dict[str, object]:
    """Move the spec and its notes to ``specs/archive/<YYYY-MM>/``, index it, commit once."""
    if not SPEC_ID.fullmatch(spec_id or ""):
        raise SpecError(f"not a spec id (S-NNNNN): {spec_id!r}")
    meta = Path(meta_dir)
    specs_dir = meta / "specs"
    files = _files_of(specs_dir, spec_id)
    if not files:
        raise SpecError(f"spec not found in specs/: {spec_id}")
    index = specs_dir / ARCHIVE / ARCHIVE_INDEX
    today = date.today()
    target = specs_dir / ARCHIVE / today.strftime("%Y-%m")
    if any(p.is_symlink() for p in (specs_dir, target.parent, target, index, *files)):
        raise SpecError(f"cannot archive {spec_id}: a file or folder of specs/ is a link")
    main = next((f for f in files if not f.stem.endswith("-notes")), files[0])
    title = title_of(safefs.read_text(specs_dir, main, MAX_SPEC_BYTES), main.stem)
    target = safefs.inside(meta, target)
    target.mkdir(parents=True, exist_ok=True)
    for file in files:
        safefs.move(meta, file, target / file.name)
    have = safefs.inside(meta, index).read_text(encoding="utf-8") if index.is_file() else ""
    line = f"{spec_id} — {title} — {today.isoformat()}\n"
    safefs.write_text(meta, index, have + ("" if not have or have.endswith("\n") else "\n") + line)
    committed = False
    if run_git(meta, "rev-parse", "--git-dir") is not None:
        git_checked(meta, "add", "-A", "--", "specs")
        git_commit(meta, f"spec: archive {spec_id} — {title}")
        committed = True
    return {
        "id": spec_id,
        "files": [f.name for f in files],
        "archived_to": target.relative_to(meta).as_posix(),
        "committed": committed,
        "next_free": next_number(meta),
    }


__all__ = [
    "BRANCH_RE",
    "REPOS_RE",
    "SpecError",
    "SpecInfo",
    "SpecRow",
    "archive",
    "heading_of",
    "list_specs",
    "next_number",
    "title_of",
    "parse_spec",
]
