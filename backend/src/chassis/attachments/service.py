"""Storing, naming and linking attachments."""

from __future__ import annotations

import contextlib
import mimetypes
import os
import secrets
import shutil
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .repository import AttachmentRepository, valid_attachment_id
from .schemas import AttachmentInfo

#: Per-file limit (D4). Read at call time so a test can lower it.
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
#: A draft can wait a few days; older folders are deleted at server start.
DRAFT_MAX_AGE_S = 7 * 24 * 60 * 60
#: Longest stored file name, extension included.
MAX_NAME_CHARS = 120
#: The four image types the server recognises from the first bytes (and sends inline).
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
_IMAGE_EXTENSIONS = {"image/png", "image/jpeg", "image/gif", "image/webp"}
_FORBIDDEN_CHARS = frozenset('/\\:*?"<>|')


class AttachmentError(Exception):
    """Base error of the attachments domain."""


class AttachmentNotFound(AttachmentError):
    """Unknown or malformed attachment id."""

    def __init__(self, attachment_id: str) -> None:
        super().__init__(f"unknown attachment: {attachment_id}")
        self.attachment_id = attachment_id


class AttachmentTooLarge(AttachmentError):
    """The upload went over ``MAX_FILE_BYTES``."""


class Attachments:
    """Drafts under ``<state_dir>/attachments`` and copies in ``<runs_dir>/<id>.files``."""

    def __init__(self, state_dir: Path, runs_dir: Path | None = None) -> None:
        base = Path(state_dir)
        runs = Path(runs_dir) if runs_dir is not None else base / "runs"
        self.repo = AttachmentRepository(base / "attachments", runs)

    def max_bytes(self) -> int:
        return MAX_FILE_BYTES

    # -- drafts -------------------------------------------------------

    def prune_old(self, now: float | None = None) -> int:
        return self.repo.prune(DRAFT_MAX_AGE_S, now=time.time() if now is None else now)

    def begin(self, raw_name: str) -> Upload:
        name = clean_name(raw_name)
        if not self.repo.root.is_dir():
            self.repo.ensure_root()
        while True:
            attachment_id = f"att-{secrets.token_hex(8)}"
            if not self.repo.folder(attachment_id).exists():
                break
        temp = self.repo.temp_path(attachment_id)
        handle = open(temp, "wb")  # noqa: SIM115 - kept open while the body streams in
        return Upload(self, attachment_id, name, temp, handle)

    def draft_path(self, attachment_id: str) -> tuple[Path, str]:
        """The stored file and its name, raising ``AttachmentNotFound`` when missing."""
        path = self.repo.draft_file(attachment_id)
        if path is None:
            raise AttachmentNotFound(attachment_id)
        return path, path.name

    def info(self, attachment_id: str) -> AttachmentInfo:
        path, name = self.draft_path(attachment_id)
        return _info_for(attachment_id, path, name)

    def resolve(self, ids: Sequence[str]) -> list[AttachmentInfo]:
        """All the ids must be stored drafts; the first unknown one fails the whole list."""
        if not ids:
            return []
        return [self.info(attachment_id) for attachment_id in ids]

    def remove(self, attachment_id: str) -> None:
        if not valid_attachment_id(attachment_id):
            return
        self.repo.remove(attachment_id)

    def discard(self, attachment_ids: Sequence[str]) -> None:
        """Remove the draft copies of files a message sent successfully."""
        for attachment_id in attachment_ids:
            if valid_attachment_id(attachment_id):
                self.repo.remove(attachment_id)

    def draft_file(self, attachment_id: str) -> AttachmentFile:
        path, name = self.draft_path(attachment_id)
        return _file_for(path, name)

    def session_file(self, run_id: str, attachment_id: str) -> AttachmentFile:
        path = self.repo.run_file(run_id, attachment_id)
        if path is None:
            raise AttachmentNotFound(attachment_id)
        return _file_for(path, path.name)

    def session_files_dir(self, run_id: str) -> Path | None:
        """The folder holding this session's copies of attached files."""
        return self.repo.session_files_dir(run_id)

    # -- session copies ----------------------------------------------

    def link(self, run_id: str, infos: Sequence[AttachmentInfo]) -> list[LinkedAttachment]:
        """Hard-link (or copy) each draft into ``<runs_dir>/<run_id>.files/<id>/<name>``."""
        linked: list[LinkedAttachment] = []
        for info in infos:
            source, name = self.draft_path(info.id)
            base = self.repo.session_files_dir(run_id)
            if base is None:
                raise AttachmentError(f"invalid run id: {run_id!r}")
            folder = base / info.id
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / name
            if not target.exists():
                try:
                    os.link(source, target)
                except OSError:
                    part = folder / f".{name}.part"
                    try:
                        shutil.copy2(source, part)
                        os.replace(part, target)
                    except OSError:
                        with contextlib.suppress(OSError):
                            part.unlink()
                        raise
            linked.append(LinkedAttachment(info=info, path=target.resolve()))
        return linked


@dataclass(frozen=True)
class AttachmentFile:
    path: Path
    name: str
    size: int
    mime: str


@dataclass(frozen=True)
class LinkedAttachment:
    info: AttachmentInfo
    path: Path


class Upload:
    """One streamed upload written to a temporary file, renamed into its folder when complete."""

    def __init__(
        self,
        owner: Attachments,
        attachment_id: str,
        name: str,
        temp: Path,
        handle: BinaryIO,
    ) -> None:
        self._owner = owner
        self.id = attachment_id
        self.name = name
        self._temp = temp
        self._handle = handle
        self._size = 0
        self._folder: Path | None = None

    def write(self, chunk: bytes) -> None:
        if not chunk:
            return
        self._size += len(chunk)
        if self._size > MAX_FILE_BYTES:
            raise AttachmentTooLarge(f"{self.name} is over {MAX_FILE_BYTES} bytes")
        self._handle.write(chunk)

    def finish(self) -> AttachmentInfo:
        self._handle.close()
        mime = mime_of(self._temp, self.name)
        folder = self._owner.repo.create_folder(self.id)
        self._folder = folder
        target = folder / self.name
        try:
            os.replace(self._temp, target)
        except OSError:
            self.abort()
            raise
        self._folder = None
        self._owner.repo.cleanup_empty_root()
        return AttachmentInfo(id=self.id, name=self.name, size=self._size, mime=mime)

    def abort(self) -> None:
        with contextlib.suppress(Exception):
            self._handle.close()
        with contextlib.suppress(OSError):
            self._temp.unlink()
        if self._folder is not None:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None
        self._owner.repo.cleanup_empty_root()


def clean_name(raw: str) -> str:
    """The stored file name: last component, no control or forbidden characters, at most 120."""
    name = (raw or "").replace("\\", "/").split("/")[-1]
    name = "".join("_" if _forbidden(ch) else ch for ch in name)
    name = name.rstrip(" .")
    if name in ("", ".", ".."):
        return "file"
    if len(name) > MAX_NAME_CHARS:
        name = _shorten(name, MAX_NAME_CHARS)
    name = name.rstrip(" .")
    return name or "file"


def _forbidden(ch: str) -> bool:
    return ch in _FORBIDDEN_CHARS or unicodedata.category(ch) == "Cc"


def _shorten(name: str, limit: int) -> str:
    """At most *limit* characters, keeping the extension when there is a reasonable one."""
    dot = name.rfind(".")
    if dot > 0 and limit - len(name[dot:]) > 0:
        suffix = name[dot:]
        return name[: limit - len(suffix)] + suffix
    return name[:limit]


def mime_of(path: Path, name: str) -> str:
    """The type from the first bytes for the four image formats, else from the name."""
    head = b""
    with contextlib.suppress(OSError), open(path, "rb") as handle:
        head = handle.read(16)
    image = _image_mime(head)
    if image is not None:
        return image
    guessed, _encoding = mimetypes.guess_type(name)
    return guessed or "application/octet-stream"


def _image_mime(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def _info_for(attachment_id: str, path: Path, name: str) -> AttachmentInfo:
    size = path.stat().st_size
    return AttachmentInfo(id=attachment_id, name=name, size=size, mime=mime_of(path, name))


def _file_for(path: Path, name: str) -> AttachmentFile:
    return AttachmentFile(path=path, name=name, size=path.stat().st_size, mime=mime_of(path, name))


def content_disposition(mime: str, name: str) -> str:
    """Images inline; anything else (SVG and HTML too) as a download."""
    kind = "inline" if mime in _IMAGE_EXTENSIONS else "attachment"
    return f"{kind}; filename=\"{_ascii_name(name)}\"; filename*=UTF-8''{_encoded_name(name)}"


def _ascii_name(name: str) -> str:
    quoted = name.replace("\\", "_").replace('"', "_")
    return "".join(ch if 32 <= ord(ch) < 127 else "_" for ch in quoted) or "file"


def _encoded_name(name: str) -> str:
    from urllib.parse import quote

    return quote(name, safe="")
