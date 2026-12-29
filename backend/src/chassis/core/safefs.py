"""The one module, with :mod:`chassis.core.atomic`, that writes, moves and deletes.

Every call names a *base*: a project's root, its ``.chassis/`` folder, the config folder. Nothing
is written, moved or deleted outside that base, and a symlink is followed only when its target is
inside: repo content cannot point chassis at the rest of the machine.

``UnsafePath`` subclasses ``OSError`` on purpose: callers that already treat a read-only folder as
"not written" (``instructions.write``, for one) degrade the same way.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path

from . import atomic, logs

#: The largest text file chassis reads whole from a project.
READ_LIMIT = 4 * 1024 * 1024


class UnsafePath(OSError):
    """A write, move or delete would leave *base* (``..``, absolute path, a symlink outside)."""


def _refuse(base: Path, path: Path) -> UnsafePath:
    """One ``write.refused`` line and the error the caller sees."""
    logs.event("core", "write.refused", path=str(path), base=str(base))
    return UnsafePath(f"write refused outside {base}: {path}")


def inside(base: Path, path: Path) -> Path:
    """``realpath(path)`` when it is ``realpath(base)`` or under it; else ``UnsafePath``."""
    real_base = Path(os.path.realpath(base))
    real = Path(os.path.realpath(path))
    if real == real_base or real.is_relative_to(real_base):
        return real
    raise _refuse(base, path)


def read_text(base: Path, path: Path, limit: int = READ_LIMIT) -> str:
    """The text of a regular file of *base*, at most *limit* bytes; ``OSError`` otherwise.

    A link to outside *base*, a device or a folder is refused before anything is read.
    """
    real = Path(os.path.realpath(path))
    real_base = Path(os.path.realpath(base))
    info = real.stat()
    if not real.is_relative_to(real_base) or not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        logs.event("core", "read.refused", path=str(path), base=str(base))
        raise UnsafePath(f"read refused: {path}")
    return real.read_text(encoding="utf-8", errors="replace")


def _no_git(base: Path, real: Path) -> None:
    """Refuse a target under a ``.git`` folder of *base*: git's own files are not chassis's."""
    relative = real.relative_to(Path(os.path.realpath(base)))
    if any(part.casefold() == ".git" for part in relative.parts):
        raise _refuse(base, real)


def _umask() -> int:
    """The process umask; reading it changes it for the blink of an eye (one user, one app)."""
    current = os.umask(0)
    os.umask(current)
    return current


def _ensure_parent(base: Path, path: Path) -> Path:
    """Check where the file's folder really is, make it, then check it again."""
    real_base = Path(os.path.realpath(base))
    real_parent = Path(os.path.realpath(path.parent))
    if real_parent != real_base and not real_parent.is_relative_to(real_base):
        raise _refuse(base, path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    return inside(base, path.parent)


def write_text(base: Path, path: Path, text: str, *, private: bool = False) -> None:
    """``write_bytes`` of *text* as UTF-8 (``\\n`` kept as is on every platform)."""
    write_bytes(base, path, text.encode("utf-8"), private=private)


def write_bytes(
    base: Path,
    path: Path,
    data: bytes,
    *,
    private: bool = False,
    keep_mode: bool = False,
) -> None:
    """Replace *path* atomically (temp file + rename); a symlink is written through."""
    path = Path(path)
    _ensure_parent(base, path)
    target = inside(base, path)  # the real target: for a symlink, where it points
    _no_git(base, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    inside(base, target.parent)
    if private:
        mode = 0o600
    elif keep_mode and target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
    else:
        mode = 0o666 & ~_umask()
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, mode)
        atomic.replace(Path(tmp), target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def append_text(base: Path, path: Path, text: str) -> None:
    """Add *text* at the end of *path*, made when missing; a symlink is appended through."""
    path = Path(path)
    _ensure_parent(base, path)
    target = inside(base, path)
    _no_git(base, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    inside(base, target.parent)
    with open(target, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def move(base: Path, src: Path, dst: Path) -> None:
    """``shutil.move``; a symlink is moved as a link (only its folder is checked)."""
    src, dst = Path(src), Path(dst)
    inside(base, src.parent)
    inside(base, dst.parent)
    _no_git(base, inside(base, dst))
    if dst.exists() or dst.is_symlink():
        inside(base, dst)  # a link to an outside folder: shutil.move would write inside it
    shutil.move(str(src), str(dst))


def _writable_then_retry(
    func: Callable[..., object],
    target: str | os.PathLike[str],
    exc: BaseException,
) -> object:
    if isinstance(exc, PermissionError):
        os.chmod(target, stat.S_IWRITE)
        return func(target)
    raise exc


def rmtree(path: Path, *, ignore_errors: bool = False) -> None:
    """Delete a folder tree; git keeps its objects read-only, and Windows refuses to delete a
    read-only file: make it writable and retry the delete once."""
    try:
        shutil.rmtree(path, onexc=_writable_then_retry)
    except OSError:
        if not ignore_errors:
            raise


def remove(base: Path, path: Path) -> None:
    """Delete a file, a symlink (the link, never its target) or a directory tree."""
    path = Path(path)
    inside(base, path.parent)
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        rmtree(path)
    else:
        path.unlink()


def rmdir(base: Path, path: Path) -> None:
    """Remove *path* only when it is an empty folder strictly inside *base*."""
    path = Path(path)
    real_base = Path(os.path.realpath(base))
    real = inside(base, path)
    if real == real_base:
        raise _refuse(base, path)
    path.rmdir()
