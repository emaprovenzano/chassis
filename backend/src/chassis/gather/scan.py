"""Step one, no model: the files that may hold a project's AI context, and why some are left out.

A source is identified by its *label* (``origin:path``), stable between runs, so a plan can name it
and a later scan finds it again. Sources are only ever read.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from ..core import safefs
from ..core.discovery import STATE_DIR_NAME
from ..core.gitutil import run_git
from ..core.pathutil import PathError, confine
from ..external.transcript import belongs_to, encode_root
from ..init.agents import BLOCK_RE
from . import survey

MAX_BYTES = 200_000
TEXT_EXT = (".md", ".mdc", ".txt")
PRUNE = frozenset({"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "build"})
#: Folders whose content is a record, not current context: routed to ``history/`` without a model.
ARCHIVE_DIRS = frozenset(
    {"context-history", "history", "archive", "archives", "old", "reports", "reviews"}
)
#: Folders of copies and agent files: left out without a model.
AGENT_DIRS = frozenset({"root-dir", "prompts", "handoffs", "handoff"})
HARNESS_FILES = (
    "CLAUDE.md", "AGENTS.md", "GEMINI.md", ".cursorrules", ".windsurfrules", ".clinerules",
    ".github/copilot-instructions.md",
)  # fmt: skip
MOCKUP_EXT = (".html", ".htm", ".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
MOCKUP_MAX_BYTES = 2_000_000
CONFIG_NAMES = frozenset({"chassis.toml", "instructions.md", ".gitignore"})
#: Name (without extension) -> role, a first guess from the file name only.
NAME_ROLES = {
    "architecture": "architecture", "data-schema": "data-schema", "schema": "data-schema",
    "data-model": "data-schema", "ui-ux": "design-system", "ux": "design-system",
    "design-system": "design-system",
    "product-rules": "product-rules", "rules": "product-rules", "roadmap": "roadmap",
    "overview": "identity", "readme": "identity", "project": "identity",
    "todo": "todo", "backlog": "todo",
}  # fmt: skip
DIR_ROLES = {"specs": "spec", "spec": "spec", "ops": "ops", "runbooks": "ops"}


@dataclass(frozen=True)
class Source:
    label: str
    path: Path
    #: ``meta``, ``harness``, ``docs``, ``native-memory``, ``survey`` or ``user``.
    kind: str
    size: int
    hash: str
    #: A first guess of the role from the path and name only (``?`` when there is none).
    guess: str
    #: The guess is a rule (archive folder, agent copy): the file is not sent to the model.
    routed: bool = False
    #: Why the file is listed but not used (empty for a usable source).
    skipped: str = ""
    #: The text of a source that is not a file (the app survey); ``None`` for a file.
    text: str | None = None


def routed_role(rel: str) -> str | None:
    """``history`` or ``skip`` when the folders in *rel* say so, else ``None``."""
    folders = {part.lower() for part in rel.split("/")[:-1]}
    if folders & ARCHIVE_DIRS:
        return "history"
    if folders & AGENT_DIRS:
        return "skip"
    return None


def guess_role(rel: str, kind: str) -> str:
    found = routed_role(rel)
    if found:
        return found
    parts = [part.lower() for part in rel.split("/")]
    for part in parts[:-1]:
        if part in DIR_ROLES:
            return DIR_ROLES[part]
    if ".cursor" in parts or parts[-1] in (".cursorrules", ".windsurfrules", ".clinerules"):
        return "agent-rules"
    stem = parts[-1].rsplit(".", 1)[0] if kind != "harness" else ""
    return NAME_ROLES.get(stem, "?")


#: Root entries that init writes (or git owns): not material to gather from.
WRITTEN_BY_CHASSIS = frozenset({".git", ".mcp.json", "opencode.json", ".claude", "chassis.toml"})


def root_has_material(root: Path) -> bool:
    """*root* holds something beyond ``.git``, ``.chassis`` and the files chassis writes."""
    for entry in root.iterdir():
        if entry.name in WRITTEN_BY_CHASSIS or entry.name == STATE_DIR_NAME:
            continue
        if entry.name in ("CLAUDE.md", "AGENTS.md") and entry.is_file() and not read_text(entry):
            continue
        return True
    return False


def last_change(path: Path) -> date:
    """The day *path* last changed in its git history, else today."""
    found = run_git(path.parent, "log", "-1", "--format=%cs", "--", path.name)
    try:
        return date.fromisoformat((found or "").strip())
    except ValueError:
        return date.today()


def read_text(path: Path) -> str:
    """The text of a source without the block chassis itself generated in agent files."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return BLOCK_RE.sub("\n", text).strip()


def source_text(source: Source) -> str:
    """The text of *source*: its own for the survey, else the file's."""
    return source.text if source.text is not None else read_text(source.path)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _source(origin: str, base: Path, path: Path, kind: str) -> Source | None:
    rel = path.relative_to(base).as_posix()
    label = f"{origin}:{rel}"
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:  # a huge file is hashed in pieces, never held whole
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
            handle.seek(0)
            head = handle.read(4096)
    except OSError as exc:
        return Source(label, path, kind, 0, "", "?", skipped=f"unreadable ({exc.strerror})")
    role = routed_role(rel)
    guess = guess_role(rel, kind)

    def skip(reason: str) -> Source:
        return Source(label, path, kind, size, digest, guess, role is not None, reason)

    if path.name in CONFIG_NAMES:
        return skip("chassis or git configuration")
    if size > MAX_BYTES:
        return skip(f"over {MAX_BYTES} bytes")
    if b"\0" in head:
        return skip("binary")
    if not read_text(path):
        return skip("empty, or only the block chassis generated")
    return Source(label, path, kind, size, digest, guess, role is not None)


def is_mockup(parts: tuple[str, ...]) -> bool:
    """A web or image file in a design or UI folder: a UI mockup, kept with ``design-system.md``."""
    if Path(parts[-1]).suffix.lower() not in MOCKUP_EXT:
        return False
    folders = [p.lower() for p in parts[:-1]]
    return any("design" in p or p.startswith("ui") for p in folders)


def _mockup(origin: str, rel: str, path: Path, kind: str) -> Source:
    size = path.stat().st_size
    if size > MOCKUP_MAX_BYTES:
        return Source(f"{origin}:{rel}", path, kind, size, "", "mockup", True,
                      f"mockup over {MOCKUP_MAX_BYTES} bytes")  # fmt: skip
    return Source(f"{origin}:{rel}", path, kind, size, _hash(path.read_bytes()), "mockup", True)


def _walk(origin: str, base: Path, kind: str, out: list[Source], *, exclude: Path | None) -> None:
    """Every file under *base*: text ones are sources, the others are listed as not text."""
    for path in sorted(base.rglob("*")):
        parts = path.relative_to(base).parts
        if any(p in PRUNE or p == STATE_DIR_NAME for p in parts[:-1]) or path.name.startswith("."):
            continue
        if not path.is_file():
            continue
        if path.is_symlink():
            try:  # a link to outside the scanned folder is not a source
                safefs.inside(base, path)
            except safefs.UnsafePath:
                continue
        if exclude is not None and path.resolve().is_relative_to(exclude):
            continue
        rel = path.relative_to(base).as_posix()
        found: Source | None
        if any(p.lower().endswith(".bak") for p in parts[:-1]):
            found = Source(f"{origin}:{rel}", path, kind, path.stat().st_size, "", "?",
                           skipped="backup copy")  # fmt: skip
        elif is_mockup(parts):
            found = _mockup(origin, rel, path, kind)
        elif path.suffix.lower() in TEXT_EXT or path.name in CONFIG_NAMES:
            found = _source(origin, base, path, kind)
        else:
            found = Source(
                f"{origin}:{rel}", path, kind, path.stat().st_size, "", "?", skipped="not text"
            )
        if found is not None:
            out.append(found)


def _opencode_targets(root: Path) -> list[Path]:
    """The files ``opencode.json`` ``instructions`` points to (paths or globs inside *root*)."""
    try:
        data = json.loads(safefs.read_text(root, root / "opencode.json"))
    except (OSError, ValueError, RecursionError):
        return []
    entries = data.get("instructions") if isinstance(data, dict) else None
    found: list[Path] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, str) or not entry or entry.startswith(("http:", "https:")):
            continue
        for match in sorted(root.glob(entry)) if not Path(entry).is_absolute() else []:
            try:
                found.append(confine(root, match.relative_to(root).as_posix()))
            except (PathError, ValueError):
                continue
    return [p for p in found if p.is_file()]


def _harness_files(base: Path) -> list[Path]:
    found = [base / name for name in HARNESS_FILES]
    rules = base / ".cursor" / "rules"
    if rules.is_dir():
        found += sorted(p for p in rules.iterdir() if p.suffix in (".md", ".mdc"))
    clines = base / ".clinerules"
    if clines.is_dir():
        found += sorted(clines.glob("*.md"))
        found = [p for p in found if p != clines]
    found += _opencode_targets(base)
    return [p for p in found if _own(base, p)]


def _own(base: Path, path: Path) -> bool:
    """A file whose real place is inside *base*: a link to outside is not a source."""
    return path.is_file() and path.resolve().is_relative_to(base.resolve())


IMPORT_RE = re.compile(r"(?<![\w@])@([\w./-][^\s)`'\"<>]*)")


def _imports(base: Path) -> list[Path]:
    """The paths ``@imported`` by the agent files and named by ``opencode.json`` in *base*."""
    named: list[str] = []
    for name in ("CLAUDE.md", "AGENTS.md"):
        try:
            text = safefs.read_text(base, base / name)
        except OSError:
            continue
        named += [m.group(1).rstrip(".,;:") for m in IMPORT_RE.finditer(text)]
    try:
        data = json.loads(safefs.read_text(base, base / "opencode.json"))
        listed = data.get("instructions") if isinstance(data, dict) else None
        named += [e for e in listed if isinstance(e, str)] if isinstance(listed, list) else []
    except (OSError, ValueError, RecursionError):
        pass
    return [(base / n).resolve() for n in named if not n.startswith(("/", "~", "http"))]


def _workspace_imports(root: Path, workspace: Path) -> list[Path]:
    """Existing paths the root's and the workspace's agent files import, inside the workspace.

    Never another chassis project's: its files and memory belong to that project.
    """
    found = []
    top = workspace.resolve()
    for base in (workspace, root):
        for path in _imports(base):
            if not path.is_relative_to(top) or path == top or not path.exists():
                continue
            holder = top / path.relative_to(top).parts[0]
            if holder != root.resolve() and (holder / STATE_DIR_NAME).exists():
                continue
            found.append(path)
    return found


def _workspace_dirs(root: Path, workspace: Path) -> list[Path]:
    """The folders a workspace's agent files import (the workspace itself is not a repo)."""
    return [p for p in _workspace_imports(root, workspace) if p.is_dir()]


def _imported_files(root: Path, workspace: Path) -> list[Path]:
    return [p for p in _workspace_imports(root, workspace) if p.is_file()]


def _user_sources(paths: Sequence[Path], target: Path) -> list[Source]:
    """The text files of the folders and files the user named, labelled ``user:<path>``."""
    out: list[Source] = []
    for given in paths:
        path = Path(given).expanduser().resolve()
        if path.is_dir():
            found: list[Source] = []
            _walk("user", path, "user", found, exclude=target)
            out += [
                replace(s, label=f"user:{path.as_posix()}/{s.label.split(':', 1)[1]}")
                for s in found
                if s.skipped != "not text" and s.guess != "mockup"
            ]
        elif path.is_file() and path.suffix.lower() in TEXT_EXT:
            one = _source("user", path.parent, path, "user")
            if one is not None:
                out.append(replace(one, label=f"user:{path.as_posix()}"))
    return out


def scan(root: Path, meta: Path, claude_dir: Path, user_paths: Sequence[Path] = ()) -> list[Source]:
    """Every source of the project at *root* (its own *meta* folder is the target, not a source),
    the files of *user_paths*, and the app survey."""
    root = root.resolve()
    target = meta.resolve()
    home = Path.home().resolve()
    out: list[Source] = []
    seen: set[Path] = set()

    def harness(origin: str, base: Path) -> None:
        for path in _harness_files(base):
            if path.resolve() in seen or path.resolve().is_relative_to(target):
                continue
            seen.add(path.resolve())
            found = _source(origin, base, path, "harness")
            if found is not None:
                out.append(found)

    harness("root", root)
    if root.parent != home and root.parent != root:
        harness("workspace", root.parent)
    docs = root / "docs"
    if docs.is_dir() and not docs.is_symlink():
        found_docs: list[Source] = []
        _walk("docs", docs, "docs", found_docs, exclude=target)
        out += [s for s in found_docs if s.skipped != "not text"]  # images in docs are noise
    workspace = root.parent
    if workspace not in (home, root) and not (workspace / ".git").exists():
        for directory in _workspace_dirs(root, workspace):
            resolved = directory.resolve()
            if target.is_relative_to(resolved) or resolved.is_relative_to(root):
                continue
            if any(resolved.is_relative_to(done) for done in seen):
                continue  # already walked, or inside a folder that was
            seen.add(resolved)
            _walk(f"workspace/{directory.name}", directory, "meta", out, exclude=target)
        for path in _imported_files(root, workspace):
            if path.resolve() in seen or any(path.resolve().is_relative_to(d) for d in seen):
                continue
            seen.add(path.resolve())
            found = _source("workspace", workspace, path, "meta")
            if found is not None and not path.resolve().is_relative_to(target):
                out.append(found)
    for origin, project in (("claude-memory", root), ("claude-memory-workspace", root.parent)):
        memory = claude_dir / "projects" / encode_root(project) / "memory"
        # Claude Code's folder name is not unique: `foo-bar` and `foo_bar` share one.
        if memory.is_dir() and belongs_to(memory.parent, project):
            _walk(origin, memory, "native-memory", out, exclude=None)
    out += _user_sources(user_paths, target)
    text = survey.build(root)
    if text:
        out.append(
            Source(survey.LABEL, root, "survey", len(text), _hash(text.encode()), "?", text=text)
        )
    return _mark_duplicates(sorted(out, key=lambda s: s.label))


def _mark_duplicates(sources: list[Source]) -> list[Source]:
    """A usable file with the same bytes as an earlier one is listed as skipped."""
    first: dict[str, str] = {}
    out = []
    for source in sources:
        if not source.skipped and source.hash and source.guess != "mockup" and source.text is None:
            key = _hash(read_text(source.path).encode("utf-8"))
            if key in first:
                source = _replace(source, f"same content as {first[key]}")
            else:
                first[key] = source.label
        out.append(source)
    return out


def _replace(source: Source, reason: str) -> Source:
    return Source(
        source.label, source.path, source.kind, source.size, source.hash, source.guess,
        source.routed, reason, source.text,
    )  # fmt: skip
