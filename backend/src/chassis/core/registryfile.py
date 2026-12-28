"""The raw ``[[projects]]`` tables of ``projects.toml``, parsed in one place.

``projects/repository.py`` turns them into entries; ``core/discovery`` reads the same tables to
choose a project's state folder. It lives in ``core`` because ``core`` may not import a domain.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from . import userdirs

FILE_NAME = "projects.toml"


def entries_path() -> Path:
    """The registry file of this machine: ``<config dir>/projects.toml``."""
    return userdirs.config_dir() / FILE_NAME


def read_entries(path: Path | None = None) -> list[dict[str, Any]]:
    """The ``[[projects]]`` tables of *path* (the user's file by default).

    A missing or broken file is an empty list: reading never fails and never writes.
    """
    file = Path(path) if path is not None else entries_path()
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    rows = data.get("projects")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]
