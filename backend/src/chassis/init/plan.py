"""What ``chassis init`` plans: the layout of a project, the steps and the refusals."""

from __future__ import annotations

import stat
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from ..core import projectconf, safefs
from ..core.discovery import (
    EMBEDDED_GITDIR,
    META_LINK,
    STATE_DIR_NAME,
    DiscoveryError,
    discover_root,
    linked_meta,
    resolve_meta,
)
from ..core.gitutil import repo_dirs, run_git

DEFAULT_SYSTEM_DIRS = (
    "/usr", "/etc", "/opt", "/var", "/tmp", "/bin", "/sbin", "/lib", "/lib64",
    "/boot", "/dev", "/proc", "/sys", "/run", "/root", "/srv",
)  # fmt: skip


SYSTEM_DIRS = DEFAULT_SYSTEM_DIRS


BROAD_LIMIT = 10


APPLIED = ("create", "add", "remove", "move")


Applier = Callable[[], object]


#: The sentences of the plan's refusals and warnings, by code. The CLI prints them as they are;
#: the app gets the code and the parameters and translates them.
MESSAGES = {
    "not_a_folder": "{path} is not a folder: check the path, or pick the folder with Browse",
    "refuse_root": "refusing the filesystem root: pick the folder of one project",
    "refuse_home": (
        "refusing {path}: it is your home folder or one of its parents. "
        "Pick the folder of one project inside it"
    ),
    "refuse_system": (
        "refusing {path}: it is inside the system folder {system}. "
        "Pick a project folder in your own files"
    ),
    "not_a_repo": (
        "{path} is not a git repo and holds no git repos: run `git init` there, "
        "or pick a folder that is a git repo or holds some"
    ),
    "inside_repo": "{path} is inside the git repo {repo}: using the repo as root",
    "broad": (
        "{path} holds {count} git repos (more than {limit}): "
        "it looks like a code folder, not a project"
    ),
    "bad_name": (
        "refusing {path}: a folder of this path has a control character or bytes that are not "
        "text in its name. Rename it first"
    ),
    "unreadable": (
        "refusing {path}: it is not a plain UTF-8 text file of this project "
        "(a folder, a device, a link to outside, or other bytes). Fix or remove it first"
    ),
    "EMBEDDED_GITDIR": EMBEDDED_GITDIR,
    "META_LINK": META_LINK,
}


class Message(NamedTuple):
    """A refusal or warning of the plan: its code and parameters; ``str()`` is the English text."""

    code: str
    params: dict[str, str | int]

    def __str__(self) -> str:
        return MESSAGES[self.code].format(**self.params)


class InitRefused(RuntimeError):
    """Init cannot or must not run here; ``code`` and ``params`` are set for a planned refusal."""

    def __init__(self, reason: str | Message) -> None:
        super().__init__(str(reason))
        self.code = reason.code if isinstance(reason, Message) else None
        self.params = reason.params if isinstance(reason, Message) else {}


class NotARepo(InitRefused):
    """No git here and none inside: the folder becomes a project only if asked (``new_repo``)."""


class _Clash(Exception):
    """The file already has a chassis-mem entry that differs from the default."""


@dataclass
class Step:
    """One line of the plan. ``action`` is create, add, move, remove, keep, edited or skip."""

    action: str
    path: Path
    note: str = ""


@dataclass
class InitPlan:
    root: Path
    meta: Path
    repair: bool = False
    removing: bool = False
    broad: bool = False
    steps: list[Step] = field(default_factory=list)
    warnings: list[Message] = field(default_factory=list)
    #: The conventions the project ends up with (what exists, plus what init was given).
    conf: projectconf.ProjectConf = field(default_factory=projectconf.ProjectConf)
    #: What init was asked to write when the project has none yet.
    git_input: dict[str, str] = field(default_factory=dict)
    checks_input: list[projectconf.Check] = field(default_factory=list)
    #: The ``[project] id`` (kept when the project has one, new otherwise) and the state folder.
    pid: str = ""
    state_dir: Path = field(default_factory=Path)
    #: The meta folder is new (or empty): init creates and commits it.
    meta_fresh: bool = False

    @property
    def changes(self) -> list[Step]:
        return [s for s in self.steps if s.action in APPLIED]

    @property
    def edited(self) -> list[Step]:
        return [s for s in self.steps if s.action == "edited"]

    def render(self) -> list[str]:
        """Human-readable plan lines, paths relative to the root."""
        title = "deinit" if self.removing else "repair" if self.repair else "init"
        lines = [f"chassis {title}: root {self.root}", f"  AI context {_rel(self.meta, self.root)}"]
        lines += [f"  warning: {w}" for w in self.warnings]
        for step in self.steps:
            note = f"  ({step.note})" if step.note else ""
            lines.append(f"  {step.action:<7} {_rel(step.path, self.root)}{note}")
        if self.edited:
            lines.append("  edited by hand: listed above, left unchanged")
        return lines


def refusal(path: Path) -> Message | None:
    """Why chassis must not treat *path* as a project root, or None."""
    resolved = path.resolve()
    if any(unicodedata.category(char) in ("Cc", "Cs") for char in str(resolved)):
        shown = str(resolved).encode("unicode_escape").decode("ascii")
        return Message("bad_name", {"path": shown})
    home = Path.home().resolve()
    if resolved == Path(resolved.anchor):
        return Message("refuse_root", {})
    if resolved == home or resolved in home.parents:
        return Message("refuse_home", {"path": str(resolved)})
    for system in SYSTEM_DIRS:
        base = Path(system).resolve()  # /tmp and /etc are symlinks on macOS
        if resolved == base or base in resolved.parents:
            return Message("refuse_system", {"path": str(resolved), "system": system})
    return None


def _git_toplevel(path: Path) -> Path | None:
    out = run_git(path, "rev-parse", "--show-toplevel")
    return Path(out.strip()).resolve() if out and out.strip() else None


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix() or "."
    except ValueError:
        return str(path)


def _layout(path: Path, new_repo: bool = False) -> tuple[Path, Path, bool, bool, list[Message]]:
    """``(root, meta, repair, broad, warnings)`` for *path*."""
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise InitRefused(Message("not_a_folder", {"path": str(path)}))
    reason = refusal(path)
    if reason:
        raise InitRefused(reason)
    warnings: list[Message] = []
    try:
        existing = discover_root(None, {}, path)
    except DiscoveryError:
        existing = None
    if existing is not None:
        try:
            meta = resolve_meta(existing)
        except DiscoveryError as exc:
            planned = Message(exc.code, dict(exc.params)) if exc.code in MESSAGES else str(exc)
            raise InitRefused(planned) from None
        return existing, meta or existing / STATE_DIR_NAME, True, False, warnings

    broad = False
    top = _git_toplevel(path)
    if top is not None:
        root = top
        if top != path:
            warnings.append(Message("inside_repo", {"path": str(path), "repo": str(top)}))
    else:
        children = [c for c in repo_dirs(path) if c[0] != "."]
        if not children and not new_repo:
            raise NotARepo(Message("not_a_repo", {"path": str(path)}))
        root = path
        broad = len(children) > BROAD_LIMIT
        if broad:
            warnings.append(
                Message("broad", {"path": str(path), "count": len(children), "limit": BROAD_LIMIT})
            )
    reason = refusal(root)
    if reason:
        raise InitRefused(reason)
    if linked_meta(root):
        raise InitRefused(Message("META_LINK", {}))
    return root, root / STATE_DIR_NAME, False, broad, warnings


def _read(path: Path, base: Path) -> str | None:
    """The text of a file init may rewrite; one it cannot read as text of *base* stops init."""
    try:
        info = path.stat()
        safefs.inside(base, path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > safefs.READ_LIMIT:
            raise InitRefused(Message("unreadable", {"path": str(path)}))
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        raise InitRefused(Message("unreadable", {"path": str(path)})) from None


def _write(base: Path, path: Path, text: str) -> None:
    safefs.write_text(base, path, text)


def _toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _step(plan: InitPlan, apply: bool, step: Step, action: Applier | None = None) -> None:
    plan.steps.append(step)
    if apply and action is not None and step.action in APPLIED:
        action()
