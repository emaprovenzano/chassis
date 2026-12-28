"""Framework-neutral path confinement."""

from __future__ import annotations

from pathlib import Path, PurePath, PurePosixPath


class PathError(ValueError):
    """*rel* is not a valid path under the base directory."""


def confine(base: Path, rel: str) -> Path:
    """Resolve *rel* under *base*; raise ``PathError`` if it escapes (``..``, absolute, symlink)."""
    if "\x00" in rel or rel.startswith(("/", "\\")) or PurePosixPath(rel).is_absolute():
        raise PathError("invalid path")
    parts = [part for part in rel.replace("\\", "/").split("/") if part not in ("", ".")]
    if ".." in parts:
        raise PathError("invalid path")
    real_base = base.resolve()
    target = real_base.joinpath(*parts).resolve()
    if not target.is_relative_to(real_base):
        raise PathError("path outside root")
    return target


def claude_absolute(path: PurePath) -> str:
    """``path`` as a Claude Code permission rule: ``//`` is the filesystem root.

    Windows paths are matched in POSIX form (``C:\\Users\\a`` is ``/c/Users/a``), so they become
    ``//c/Users/a``.
    """
    if path.drive and len(path.drive) == 2 and path.drive[1] == ":":
        rest = path.as_posix()[2:].lstrip("/")
        return f"//{path.drive[0].lower()}/{rest}"
    return f"/{path.as_posix()}"
