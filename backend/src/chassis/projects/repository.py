"""The project registry, ``~/.config/chassis/projects.toml``: ids, names, paths and memory ids.

Deleting the file loses nothing that adding the projects again does not restore: the memory,
runs and settings of a project stay in its own folder.
"""

from __future__ import annotations

import builtins
import hashlib
import json
import os
import re
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ..core import discovery, registryfile
from ..core.discovery import DiscoveryError, resolve_meta
from ..core.project import project_name
from .errors import CopiedProject, ProjectIdTaken, ProjectNotFound, ProjectRestricted

SLUG_MAX = 24


class RegistryUnwritable(ValueError):
    """A name or path that cannot be stored in ``projects.toml``."""


def _toml_str(value: str) -> str:
    """A TOML basic string: JSON escapes, DEL escaped, other characters as they are."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


@dataclass(frozen=True)
class EditorRow:
    """One folder of the project and the editor it opens in, on this machine.

    ``path`` is relative to the project root, ``"."`` for the root itself; ``editor`` empty means
    the machine default. It is machine-local on purpose: it never travels with the memory.
    """

    path: str
    editor: str


@dataclass(frozen=True)
class ProjectEntry:
    id: str
    name: str
    path: Path
    #: The id the project's memory carries (``[project] id`` in ``.chassis/chassis.toml``), kept
    #: when the project is added or relocated: a moved folder is the same project by it.
    memory_id: str | None = None
    #: The folders this project opens in an editor on this machine.
    editors: tuple[EditorRow, ...] = ()
    #: The rows were chosen here (even none): the UI then shows exactly them, not the default row.
    editors_configured: bool = False
    #: The person trusts this folder's content: its checks run and sessions load its settings.
    #: A project without the key in ``projects.toml`` is Restricted.
    trusted: bool = False
    #: The fingerprint of the checks the person last accepted, when the project is trusted.
    checks_accepted: str | None = None

    def is_available(self) -> bool:
        """The folder exists and still has its ``.chassis`` folder."""
        try:
            return self.path.is_dir() and resolve_meta(self.path) is not None
        except DiscoveryError:
            # `.chassis` became a git directory (a pull can add it): the project is unavailable,
            # never a broken list or a failed start.
            return False


@dataclass(frozen=True)
class Match:
    """What a folder is to the registry: its own project, a moved one, or a copy of one.

    ``same``: the registered folder itself. ``copy``: another folder whose memory carries the id
    of a project whose own folder is still there. ``moved``: that folder is gone, or exists
    without the id, so the entry follows the folder when it is added.
    """

    entry: ProjectEntry
    kind: Literal["same", "moved", "copy"]


def _editors_of(raw: dict[str, object]) -> tuple[tuple[EditorRow, ...], bool]:
    """The editor rows of one registry entry and whether they were chosen here.

    An ``editors = []`` saved by the person stays empty, so the card shows no editor buttons by
    their choice.
    """
    rows: list[EditorRow] = []
    stored = raw.get("editors")
    if isinstance(stored, list):
        for row in stored:
            if not isinstance(row, dict):
                continue
            path, editor = row.get("path"), row.get("editor")
            if isinstance(path, str) and isinstance(editor, str):
                rows.append(EditorRow(path.strip() or ".", editor.strip()))
        return tuple(rows), True
    return (), False


def _entry_block(entry: ProjectEntry) -> str:
    """One ``[[projects]]`` table: ids, paths and this machine's editor rows."""
    lines = [
        "[[projects]]",
        f"id = {_toml_str(entry.id)}",
        f"name = {_toml_str(entry.name)}",
        f"path = {_toml_str(str(entry.path))}",
    ]
    if entry.memory_id:
        lines.append(f"memory_id = {_toml_str(entry.memory_id)}")
    if entry.editors_configured:
        rows = ", ".join(
            f"{{ path = {_toml_str(row.path)}, editor = {_toml_str(row.editor)} }}"
            for row in entry.editors
        )
        lines.append(f"editors = [{rows}]")
    if entry.trusted:
        lines.append("trusted = true")
    if entry.checks_accepted:
        lines.append(f"checks_accepted = {_toml_str(entry.checks_accepted)}")
    return "\n".join(lines)


def memory_id_of(entry: ProjectEntry) -> str | None:
    """The memory id of *entry*: the stored one, else the id read from its folder."""
    return entry.memory_id or discovery.project_id(entry.path)


def slug(name: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:SLUG_MAX].strip("-")
    return text or "project"


def project_id(name: str, path: Path) -> str:
    digest = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:6]  # noqa: S324 - not a secret
    return f"{slug(name)}-{digest}"


def display_name(path: Path) -> str:
    try:
        meta = resolve_meta(path)
    except DiscoveryError:
        return path.name
    return project_name(meta, path) if meta is not None else path.name


class ProjectRegistry:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def list(self) -> list[ProjectEntry]:
        """The registered projects, as stored: reading never writes the registry."""
        return self._read()

    def _read(self) -> builtins.list[ProjectEntry]:
        entries: list[ProjectEntry] = []
        for raw in registryfile.read_entries(self.path):
            ident, name, path = raw.get("id"), raw.get("name"), raw.get("path")
            memory_id = raw.get("memory_id")
            if all(isinstance(v, str) and v for v in (ident, name, path)):
                trusted = raw.get("trusted")
                accepted = raw.get("checks_accepted")
                entries.append(
                    ProjectEntry(
                        cast(str, ident),
                        cast(str, name),
                        Path(cast(str, path)),
                        memory_id if isinstance(memory_id, str) and memory_id else None,
                        *_editors_of(raw),
                        trusted is True,
                        accepted if isinstance(accepted, str) and accepted else None,
                    )
                )
        return entries

    def get(self, ident: str) -> ProjectEntry:
        for entry in self.list():
            if entry.id == ident:
                return entry
        raise ProjectNotFound(ident)

    def find_by_path(self, path: Path) -> ProjectEntry | None:
        resolved = Path(path).expanduser().resolve()
        return next((e for e in self.list() if e.path.resolve() == resolved), None)

    def find(self, path: Path) -> Match | None:
        """What *path* is to the registry; reading never writes it.

        The folder's own entry, else the entry whose memory id the folder carries: a *copy* when
        the registered folder still exists with that id, a *moved* project when it does not.
        """
        resolved = Path(path).expanduser().resolve()
        entries = self.list()
        same = next((e for e in entries if e.path.resolve() == resolved), None)
        if same is not None:
            return Match(same, "same")
        ident = discovery.project_id(resolved)
        if not ident:
            return None
        entry = next((e for e in entries if memory_id_of(e) == ident), None)
        if entry is None:
            return None
        if entry.path.is_dir() and discovery.project_id(entry.path) == memory_id_of(entry):
            return Match(entry, "copy")
        return Match(entry, "moved")

    def add(self, path: Path, name: str | None = None) -> ProjectEntry:
        """Register *path* (once); returns the existing entry when it is already there.

        A moved folder points its entry at the new path; a copy is refused, because it becomes a
        new project only once it has an id and a name of its own (``projects.service.add``).
        """
        resolved = Path(path).expanduser().resolve()
        with self._lock:
            found = self.find(resolved)
            if found is not None:
                if found.kind == "copy":
                    raise CopiedProject(found.entry.name)
                if found.kind == "same":
                    return found.entry
                updated = ProjectEntry(
                    found.entry.id,
                    found.entry.name,
                    resolved,
                    found.entry.memory_id or discovery.project_id(resolved),
                    found.entry.editors,
                    found.entry.editors_configured,
                    found.entry.trusted,
                    found.entry.checks_accepted,
                )
                self._save([updated if e.id == found.entry.id else e for e in self.list()])
                return updated
            label = name or display_name(resolved)
            entry = ProjectEntry(
                project_id(label, resolved), label, resolved, discovery.project_id(resolved)
            )
            self._save([*self.list(), entry])
            return entry

    def remove(self, ident: str) -> None:
        with self._lock:
            entries = self.list()
            kept = [e for e in entries if e.id != ident]
            if len(kept) == len(entries):
                raise ProjectNotFound(ident)
            self._save(kept)

    def relocate(self, ident: str, path: Path) -> ProjectEntry:
        """Point an existing project to a new folder; its registry id stays."""
        with self._lock:
            entries = self.list()
            target = Path(path).expanduser().resolve()
            found = next((e for e in entries if e.id == ident), None)
            if found is None:
                raise ProjectNotFound(ident)
            # A new folder is new content: the trust choice and the accepted checks are cleared.
            moved = ProjectEntry(
                found.id,
                found.name,
                target,
                discovery.project_id(target),
                found.editors,
                found.editors_configured,
            )
            self._save([moved if e.id == ident else e for e in entries])
            return moved

    def set_editors(self, ident: str, rows: builtins.list[EditorRow]) -> ProjectEntry:
        """The folders this project opens in an editor on this machine."""
        with self._lock:
            entries = self.list()
            found = next((e for e in entries if e.id == ident), None)
            if found is None:
                raise ProjectNotFound(ident)
            updated = ProjectEntry(
                found.id,
                found.name,
                found.path,
                found.memory_id,
                tuple(rows),
                True,
                found.trusted,
                found.checks_accepted,
            )
            self._save([updated if e.id == ident else e for e in entries])
            return updated

    def set_memory_id(self, ident: str, memory_id: str) -> ProjectEntry:
        """Record the id the imported memory carries; the registry id and path stay.

        ``ProjectIdTaken`` when another entry already carries it: two projects never share a
        memory id, the key of the state folder and of the backup branch.
        """
        with self._lock:
            entries = self.list()
            found = next((e for e in entries if e.id == ident), None)
            if found is None:
                raise ProjectNotFound(ident)
            taken = next(
                (
                    entry
                    for entry in entries
                    if entry.id != ident and memory_id_of(entry) == memory_id
                ),
                None,
            )
            if taken is not None:
                raise ProjectIdTaken(taken.name)
            updated = ProjectEntry(
                found.id,
                found.name,
                found.path,
                memory_id,
                found.editors,
                found.editors_configured,
                found.trusted,
                found.checks_accepted,
            )
            self._save([updated if e.id == ident else e for e in entries])
            return updated

    def set_trust(self, ident: str, trusted: bool, checks_hash: str | None) -> ProjectEntry:
        """Store the person's trust choice; trusting accepts the checks shown with it.

        Restricting clears the accepted checks: a restricted project's checks never run.
        """
        with self._lock:
            entries = self.list()
            found = next((e for e in entries if e.id == ident), None)
            if found is None:
                raise ProjectNotFound(ident)
            updated = ProjectEntry(
                found.id,
                found.name,
                found.path,
                found.memory_id,
                found.editors,
                found.editors_configured,
                trusted,
                checks_hash if trusted else None,
            )
            self._save([updated if e.id == ident else e for e in entries])
            return updated

    def accept_checks(self, ident: str, checks_hash: str | None) -> ProjectEntry:
        """Record the checks the person accepted; only a trusted project can accept them."""
        with self._lock:
            entries = self.list()
            found = next((e for e in entries if e.id == ident), None)
            if found is None:
                raise ProjectNotFound(ident)
            if not found.trusted:
                raise ProjectRestricted(found.name)
            updated = ProjectEntry(
                found.id,
                found.name,
                found.path,
                found.memory_id,
                found.editors,
                found.editors_configured,
                found.trusted,
                checks_hash,
            )
            self._save([updated if e.id == ident else e for e in entries])
            return updated

    def store_missing_ids(self) -> int:
        """Give the entries without a ``memory_id`` the id their folder carries, once per start.

        Only when no other entry carries that id (stored, or read from its folder): two entries
        with the same id stay without one, and ``discovery.state_dir_for`` refuses them until the
        person resolves it in chassis. Writes the file only when something changed.
        """
        with self._lock:
            entries = self.list()
            ids = [memory_id_of(entry) for entry in entries]
            filled: list[ProjectEntry] = []
            changed = False
            for entry in entries:
                read = discovery.project_id(entry.path) if entry.memory_id is None else None
                if read is not None and ids.count(read) == 1:
                    entry = ProjectEntry(
                        entry.id,
                        entry.name,
                        entry.path,
                        read,
                        entry.editors,
                        entry.editors_configured,
                        entry.trusted,
                        entry.checks_accepted,
                    )
                    changed = True
                filled.append(entry)
            if changed:
                self._save(filled)
            return sum(
                1 for before, after in zip(entries, filled, strict=True) if before is not after
            )

    def _save(self, entries: builtins.list[ProjectEntry]) -> None:
        body = "\n".join(_entry_block(entry) for entry in entries)
        try:
            tomllib.loads(body)  # never persist what cannot be read back
            data = body.encode("utf-8")
        except (tomllib.TOMLDecodeError, UnicodeEncodeError) as exc:
            raise RegistryUnwritable(str(exc)) from None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, self.path)
