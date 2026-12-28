"""Project metadata: name, root and meta directory."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import Settings
from .gitutil import repo_dirs
from .tomlfile import read_repo

METADATA_FILE = "chassis.toml"


def project_name(meta_dir: Path, root: Path | None = None) -> str:
    """``name`` from ``<meta_dir>/chassis.toml``, else the name of *root*."""
    name = _metadata_name(meta_dir / METADATA_FILE)
    if name:
        return name
    return root.name if root is not None else meta_dir.name


def meta_path(settings: Settings) -> str:
    """The meta dir relative to the root (absolute when it lies outside the root)."""
    try:
        return settings.meta_dir.relative_to(settings.root).as_posix()
    except ValueError:
        return str(settings.meta_dir)


def project_info(settings: Settings) -> dict[str, Any]:
    """Return the payload of ``GET /api/project``."""
    return {
        "name": project_name(settings.meta_dir, settings.root),
        "root": str(settings.root),
        "meta_dir": str(settings.meta_dir),
        "meta_path": meta_path(settings),
        "repos": [rel for rel, _ in repo_dirs(settings.root)],
    }


def _metadata_name(path: Path) -> str | None:
    data = read_repo(path.parent, path)
    if data is None:
        return None
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return None
