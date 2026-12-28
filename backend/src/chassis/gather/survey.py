"""The app survey: what the project itself says, read from the project and not from AI files.

No model is involved. The text is the ground truth the plan weighs the docs against: where a doc
contradicts it, the code wins. It is size-capped, and it is only ever read from the project.
"""

from __future__ import annotations

from pathlib import Path

from ..core.gitutil import run_git

LABEL = "app:survey"
MAX_CHARS = 24_000
README_CHARS = 3_000
MANIFEST_CHARS = 2_500
CONTRACT_CHARS = 1_500
MAX_CONTRACTS = 3
PER_FOLDER = 40
LOG_SUBJECTS = 50
#: Vendored, build and cache folders (and every folder starting with a dot) are out of the tree.
EXCLUDED = frozenset(
    {
        "node_modules", "vendor", "dist", "build", "target", "out", "coverage", "site-packages",
        "__pycache__", "venv", "env", "bower_components", "Pods",
    }
)  # fmt: skip
MANIFESTS = (
    "pyproject.toml", "package.json", "Cargo.toml", "go.mod", "pom.xml", "build.gradle",
    "build.gradle.kts", "composer.json", "Gemfile", "requirements.txt", "setup.py",
)  # fmt: skip
ENTRY_NAMES = frozenset(
    {
        "main.py", "__main__.py", "app.py", "server.py", "cli.py", "manage.py", "main.go",
        "main.rs", "main.ts", "main.tsx", "main.js", "index.ts", "index.tsx", "index.js",
        "App.tsx", "Application.java", "Program.cs",
    }
)  # fmt: skip
CONTRACT_NAMES = frozenset(
    {
        "openapi.json",
        "openapi.yaml",
        "openapi.yml",
        "swagger.json",
        "swagger.yaml",
        "schema.graphql",
    }
)
CONTRACT_SUFFIXES = (".proto",)
ENTRY_DEPTH = 3


def _skip(name: str) -> bool:
    return name.startswith(".") or name in EXCLUDED or name.endswith(".egg-info")


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        return []


def _head(path: Path, limit: int) -> str:
    try:
        with path.open("rb") as handle:  # a cut character at the end is replaced, never read on
            text = handle.read(limit * 4 + 4).decode("utf-8", errors="replace").strip()
    except OSError:
        return ""
    return text if len(text) <= limit else text[:limit] + "\n[...cut]"


def _tree(root: Path) -> list[str]:
    """The folders two levels deep, each with its entries (a file name, or a folder with ``/``)."""
    lines: list[str] = []

    def entries(folder: Path, indent: str, level: int) -> None:
        kids = [p for p in _children(folder) if not _skip(p.name) and not p.is_symlink()]
        for kid in kids[:PER_FOLDER]:
            lines.append(f"{indent}{kid.name}{'/' if kid.is_dir() else ''}")
            if kid.is_dir() and level < 2:
                entries(kid, indent + "  ", level + 1)
        if len(kids) > PER_FOLDER:
            lines.append(f"{indent}... {len(kids) - PER_FOLDER} more")

    entries(root, "", 1)
    return lines


def _find(root: Path) -> tuple[list[str], list[Path]]:
    """Entry points and API contract files up to ``ENTRY_DEPTH`` levels down."""
    entries: list[str] = []
    contracts: list[Path] = []

    def walk(folder: Path, depth: int) -> None:
        for kid in _children(folder):
            if _skip(kid.name) or kid.is_symlink():
                continue
            rel = kid.relative_to(root).as_posix()
            if kid.is_dir():
                if depth < ENTRY_DEPTH:
                    walk(kid, depth + 1)
            elif kid.name in ENTRY_NAMES:
                entries.append(rel)
            elif kid.name in CONTRACT_NAMES or kid.suffix in CONTRACT_SUFFIXES:
                contracts.append(kid)

    walk(root, 1)
    return entries, contracts


def _own(root: Path, path: Path) -> bool:
    """A regular file whose real place is inside *root*: a link to outside is not the project's."""
    return path.is_file() and path.resolve().is_relative_to(root.resolve())


def build(root: Path) -> str:
    """The survey of the project at *root*, or an empty string when there is nothing to say."""
    parts: list[str] = []
    for readme in sorted(p for p in root.glob("README*") if _own(root, p)):
        parts.append(f"## {readme.name}\n{_head(readme, README_CHARS)}")
    for name in MANIFESTS:
        if _own(root, root / name):
            parts.append(f"## {name}\n{_head(root / name, MANIFEST_CHARS)}")
    tree = _tree(root)
    if tree:
        parts.append("## Folders (two levels)\n" + "\n".join(tree))
    entries, contracts = _find(root)
    if entries:
        parts.append("## Entry points\n" + "\n".join(entries[:30]))
    if contracts:
        shown = [f"{c.relative_to(root).as_posix()}\n{_head(c, CONTRACT_CHARS)}" for c in contracts]
        parts.append("## API contract files\n" + "\n\n".join(shown[:MAX_CONTRACTS]))
        if len(contracts) > MAX_CONTRACTS:
            more = [c.relative_to(root).as_posix() for c in contracts[MAX_CONTRACTS:][:10]]
            parts.append("(more contract files: " + ", ".join(more) + ")")
    log = run_git(root, "log", f"-{LOG_SUBJECTS}", "--format=%s")
    if log and log.strip():
        parts.append("## Recent commit subjects\n" + log.strip())
    text = "\n\n".join(parts)
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n[...cut]"
