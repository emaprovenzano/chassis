"""Files on disk for attachments: drafts under ``<state_dir>/attachments`` and session copies."""

from __future__ import annotations

import contextlib
import re
import shutil
import time
from pathlib import Path

from ..core import userdirs
from ..runs.registry import RUN_ID_RE

#: ``att-`` plus 16 hex characters; checked full-match wherever an id comes in.
ATTACHMENT_ID_RE = re.compile(r"^att-[0-9a-f]{16}$")


def valid_attachment_id(attachment_id: str) -> bool:
    return bool(ATTACHMENT_ID_RE.fullmatch(attachment_id))


def _single_file(folder: Path) -> Path | None:
    """The one stored file of an attachment folder, or ``None``."""
    if folder.is_symlink() or not folder.is_dir():
        return None
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return None
    if len(entries) != 1:
        return None
    path = entries[0]
    if path.is_symlink() or not path.is_file():
        return None
    return path


class AttachmentRepository:
    """Owns the folders on disk; knows nothing about limits, names or types."""

    def __init__(self, root: Path, runs_dir: Path) -> None:
        self.root = Path(root)
        self.runs_dir = Path(runs_dir)

    def folder(self, attachment_id: str) -> Path:
        if not valid_attachment_id(attachment_id):
            raise ValueError(f"invalid attachment id: {attachment_id!r}")
        return self.root / attachment_id

    def create_folder(self, attachment_id: str) -> Path:
        return userdirs.private_dir(self.folder(attachment_id))

    def temp_path(self, attachment_id: str) -> Path:
        return self.root / f".{attachment_id}.part"

    def ensure_root(self) -> Path:
        return userdirs.private_dir(self.root)

    def cleanup_empty_root(self) -> None:
        with contextlib.suppress(OSError):
            self.root.rmdir()

    def draft_file(self, attachment_id: str) -> Path | None:
        try:
            folder = self.folder(attachment_id)
        except ValueError:
            return None
        return _single_file(folder)

    def remove(self, attachment_id: str) -> bool:
        try:
            folder = self.folder(attachment_id)
        except ValueError:
            return False
        if folder.is_symlink() or not folder.is_dir():
            return False
        shutil.rmtree(folder, ignore_errors=True)
        return True

    def session_files_dir(self, run_id: str) -> Path | None:
        if not RUN_ID_RE.fullmatch(run_id):
            return None
        return self.runs_dir / f"{run_id}.files"

    def session_attachment_dir(self, run_id: str, attachment_id: str) -> Path | None:
        if not valid_attachment_id(attachment_id):
            return None
        base = self.session_files_dir(run_id)
        if base is None:
            return None
        return base / attachment_id

    def run_file(self, run_id: str, attachment_id: str) -> Path | None:
        folder = self.session_attachment_dir(run_id, attachment_id)
        if folder is None:
            return None
        return _single_file(folder)

    def prune(self, max_age_s: float, now: float | None = None) -> int:
        """Delete draft folders (and stale temp files) older than *max_age_s* seconds."""
        if not self.root.is_dir():
            return 0
        cutoff = (time.time() if now is None else now) - max_age_s
        removed = 0
        try:
            entries = list(self.root.iterdir())
        except OSError:
            return 0
        for entry in entries:
            is_draft = valid_attachment_id(entry.name) and entry.is_dir() and not entry.is_symlink()
            is_temp = (
                entry.name.startswith(".") and entry.name.endswith(".part") and entry.is_file()
            )
            if not (is_draft or is_temp):
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    if entry.is_dir():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
        return removed
