"""Path confinement shared by the files and memory APIs (HTTP flavour)."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from ..core.pathutil import PathError
from ..core.pathutil import confine as _confine


def confine(base: Path, rel: str) -> Path:
    """Resolve *rel* under *base*; raise 400 if it escapes (``..``, absolute, symlink)."""
    try:
        return _confine(base, rel)
    except PathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
