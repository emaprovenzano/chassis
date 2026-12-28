"""Find the project root and its meta directory without any absolute path in the code.

Root: ``--root`` flag, then ``CHASSIS_ROOT``, then the nearest ancestor of the working
directory holding ``.chassis/chassis.toml``. The meta directory is always
``<root>/.chassis/``.

Machine state (runs, staging queue, worktrees) lives outside the repo, in
``$XDG_STATE_HOME/chassis/projects/<id>/``, keyed by the ``[project] id`` of ``chassis.toml``;
the registry says which ids are in use, so a repo cannot pick another project's folder.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import registryfile, tomlfile, userdirs

ROOT_ENV = "CHASSIS_ROOT"
STATE_DIR_NAME = ".chassis"
CONF = Path(STATE_DIR_NAME) / "chassis.toml"
ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
METADATA_FILE = "chassis.toml"
NOT_A_PROJECT = "not a chassis project (run: chassis init)"
NO_ID = "this project has no id (run: chassis init)"
ID_CHANGED = (
    "the project id in .chassis/chassis.toml changed ({pid}, registered {memory_id}): "
    'put back id = "{memory_id}", or remove the project from chassis and add it again'
)
ID_TAKEN = (
    "this folder carries the id of the project {name}: add it from chassis to give it its own"
)
EMBEDDED_GITDIR = (
    "the .chassis folder of this project is itself a git repository: chassis will not use it"
)
META_LINK = (
    "the .chassis folder of this project, or its memory, context or specs folder, is a link to "
    "another place: chassis will not use it"
)


class DiscoveryError(RuntimeError):
    """The project root or meta directory cannot be determined.

    ``code`` and ``params`` are set for the refusals the app shows on a project card.
    """

    def __init__(self, message: str, code: str = "", params: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.params = params or {}


def read_conf(root: Path) -> dict[str, object] | None:
    """``<root>/.chassis/chassis.toml`` as a dict, or None when it is missing or broken."""
    return tomlfile.read_repo(root, root / CONF)


def project_id(root: Path) -> str | None:
    """The ``[project] id`` of the project at *root*, if it has one."""
    return _id_of(read_conf(root))


def _id_of(data: dict[str, object] | None) -> str | None:
    project = data.get("project") if data else None
    found = project.get("id") if isinstance(project, dict) else None
    return found if isinstance(found, str) and ID_RE.match(found) else None


def _entry_root(entry: dict[str, Any]) -> Path | None:
    path = entry.get("path")
    if not isinstance(path, str) or not path:
        return None
    try:
        return Path(path).expanduser().resolve()
    except OSError:
        return None


def _entry_id(entry: dict[str, Any]) -> str | None:
    """The id an entry carries: the stored ``memory_id``, else the one read from its folder."""
    stored = entry.get("memory_id")
    if isinstance(stored, str) and stored:
        return stored
    path = _entry_root(entry)
    return project_id(path) if path is not None else None


def state_dir_for(root: Path | None = None, meta: Path | None = None) -> Path:
    """Where the machine state of a project lives (see the module docstring).

    The id comes from the repo, but the registry decides whether it may key a state folder: a
    folder without an id, with an id that changed, or with another project's id is refused.
    """
    pid = project_id(root) if root is not None else None
    if pid is None and meta is not None:
        pid = _id_of(tomlfile.read_repo(meta, meta / METADATA_FILE))
        if pid is None:
            pid = project_id(meta.resolve().parent)
    if pid is None:
        raise DiscoveryError(NO_ID, "NO_ID")
    project_root = (
        Path(root).expanduser().resolve()
        if root is not None
        else Path(meta or ".").resolve().parent
    )
    entries = registryfile.read_entries()
    own = next((entry for entry in entries if _entry_root(entry) == project_root), None)
    if own is not None:
        stored = own.get("memory_id")
        if isinstance(stored, str) and stored and stored != pid:
            raise DiscoveryError(
                ID_CHANGED.format(pid=pid, memory_id=stored),
                "ID_CHANGED",
                {"pid": pid, "memory_id": stored},
            )
    for entry in entries:
        if entry is own:
            continue
        if _entry_id(entry) == pid:
            name = entry.get("name")
            label = name if isinstance(name, str) else pid
            raise DiscoveryError(ID_TAKEN.format(name=label), "ID_TAKEN", {"name": label})
    return userdirs.state_dir() / "projects" / pid


def is_root(directory: Path) -> bool:
    """Whether *directory* holds ``.chassis/chassis.toml``."""
    return (directory / CONF).is_file()


def embedded_gitdir(meta: Path) -> bool:
    """Whether *meta* looks like a git directory itself, with no ``.git`` of its own.

    A clone can commit ``HEAD``, ``config``, ``objects/`` and ``refs/`` under ``.chassis/``: git
    would then take the folder as its git directory and load the repo's config.
    """
    if (meta / ".git").exists():
        return False
    return (meta / "HEAD").is_file() or (meta / "objects").is_dir() or (meta / "refs").is_dir()


def linked_meta(root: Path) -> bool:
    """Whether ``<root>/.chassis`` is a link, or lands outside *root* (a symlink, or a Windows
    junction), or its ``memory``, ``context`` or ``specs`` folder is one or lands outside it."""
    meta = Path(root) / STATE_DIR_NAME
    if meta.is_symlink() or (meta.exists() and meta.resolve().parent != Path(root).resolve()):
        return True
    resolved = meta.resolve()
    for name in ("memory", "context", "specs"):
        folder = meta / name
        if folder.is_symlink() or (
            folder.exists() and not folder.resolve().is_relative_to(resolved)
        ):
            return True
    return False


def resolve_meta(root: Path) -> Path | None:
    """The meta dir of *root*: always ``.chassis/``, when *root* holds a ``chassis.toml``.

    A ``.chassis`` that is itself a git directory is refused (``DiscoveryError``): chassis never
    uses it. A ``.chassis`` that is a link is refused the same way.
    """
    if linked_meta(root):
        raise DiscoveryError(META_LINK, "META_LINK")
    if not (root / CONF).is_file():
        return None
    meta = (root / STATE_DIR_NAME).resolve()
    if embedded_gitdir(meta):
        raise DiscoveryError(EMBEDDED_GITDIR, "EMBEDDED_GITDIR")
    return meta


def discover_root(
    flag: Path | None = None,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> Path:
    """Resolve the project root as described in the module docstring."""
    if flag is not None:
        return Path(flag).expanduser().resolve()
    environ = os.environ if env is None else env
    configured = environ.get(ROOT_ENV, "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    start = (cwd or Path.cwd()).resolve()
    for directory in (start, *start.parents):
        if is_root(directory):
            return directory
    raise DiscoveryError(NOT_A_PROJECT)
