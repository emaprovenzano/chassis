"""The links inside a project that lead to a folder its agents may not edit."""

from __future__ import annotations

import os
from pathlib import Path

#: Folders that hold code of others or build output: large, and no place for a project's own link.
SKIPPED = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "target"})
#: The walk runs at each start: it stops here in a very large project.
MAX_ENTRIES = 50_000


def links_into(cwd: Path, targets: tuple[Path, ...]) -> list[Path]:
    """The links under *cwd* whose real place is inside *targets*, or holds one of them."""
    real = [Path(os.path.realpath(target)) for target in targets]
    found: list[Path] = []
    seen = 0
    for base, folders, files in os.walk(cwd):
        folders[:] = [name for name in folders if name not in SKIPPED]
        for name in (*folders, *files):
            seen += 1
            path = Path(base) / name
            if not path.is_symlink():
                continue
            place = Path(os.path.realpath(path))
            if any(place.is_relative_to(root) or root.is_relative_to(place) for root in real):
                found.append(path)
        if seen > MAX_ENTRIES:
            break
    return found
