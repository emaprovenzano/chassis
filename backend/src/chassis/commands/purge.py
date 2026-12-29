"""``chassis purge``: remove everything chassis wrote on this machine.

Removed: the user folders (config, data, state), the desktop launcher and, for every registered
project, what ``init`` added plus its ``.chassis/`` folder (the project memory). Never touched: the
agents' own logins and data, the project sources and git history, the remote backup repository and
the program itself.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..connections import keyring_store
from ..connections.connection import load_connections
from ..core import discovery, safefs, tomlfile, userdirs
from ..core.discovery import STATE_DIR_NAME, DiscoveryError, resolve_meta
from ..init.deinit import deinit_project
from ..init.plan import InitPlan
from ..launchers import desktop_uninstall
from ..memory import backup
from ..memory import sync as memory_sync
from . import common, launcher, output

CONFIRM_WORD = "purge"
LOST_LINE = "These memories are not backed up: they will be lost for good"
BACKUP_HINT = (
    "Back them up first: `chassis mem push` (Settings > Memory > Back up now), "
    "or `chassis mem export <file>`"
)
KEYS_LINE = (
    "The API keys saved by chassis ({count}) will be deleted from the system keyring: "
    "you will need to enter them again"
)
PROGRAM_HINT = "To remove the program too: uv tool uninstall chassis-ai"


@dataclass
class Memory:
    """One memory and whether a backup holds its latest state."""

    name: str
    path: Path
    state: str
    backed_up: bool


@dataclass
class ProjectPlan:
    name: str
    root: Path
    deinit: InitPlan
    #: The project memory folder that goes: ``<root>/.chassis``; a meta folder elsewhere stays.
    meta: Path | None


@dataclass
class Plan:
    machine: list[Path] = field(default_factory=list)
    launcher: list[str] = field(default_factory=list)
    projects: list[ProjectPlan] = field(default_factory=list)
    memories: list[Memory] = field(default_factory=list)
    #: Keyring entry names (service ``chassis``) that exist now; never their values.
    keys: list[str] = field(default_factory=list)
    keyring_unreachable: bool = False

    @property
    def unbacked(self) -> list[Memory]:
        return [memory for memory in self.memories if not memory.backed_up]


def _memory_state(
    name: str, path: Path, branch: str, url: str, pushes: dict[str, str]
) -> Memory | None:
    """Backed up when a backup is set, this memory was pushed, and nothing came after the push."""
    if not path.is_dir() or not any(path.iterdir()):
        return None  # nothing there: nothing to lose
    if not url:
        return Memory(name, path, "NOT backed up (no backup repository set)", False)
    pushed = pushes.get(branch)
    unsent = (
        memory_sync.unpushed(path, backup.BACKUP_REMOTE, branch)
        if (path / ".git").exists()
        else None
    )
    if pushed is None or unsent is None:
        return Memory(name, path, "NOT backed up (never backed up)", False)
    if unsent > 0:
        return Memory(name, path, f"NOT backed up ({unsent} changes after the last backup)", False)
    return Memory(name, path, f"backed up {pushed.replace('T', ' ')}", True)


def _keyring_entries() -> tuple[list[str], bool]:
    """The entries chassis saved in the system keyring (the references of connections.toml that
    have a value), and whether the keyring could not be read."""
    names = sorted(
        {
            str(connection.secret["keyring"])
            for connection in load_connections(userdirs.connections_file()).values()
            if connection.secret.get("keyring")
        }
    )
    found: list[str] = []
    unreachable = False
    for name in names:
        try:
            if keyring_store.get(name) is not None:
                found.append(name)
        except Exception:  # noqa: BLE001 - a locked or missing keyring is a warning, not a stop
            unreachable = True
    return found, unreachable


def build_plan() -> Plan:
    """Everything purge would do, read only (no remote is attached, nothing is written)."""
    plan = Plan()
    plan.machine = [path for path in userdirs.chassis_dirs() if path.exists()]
    try:
        plan.launcher = desktop_uninstall(dry_run=True)
    except (OSError, RuntimeError) as exc:
        plan.launcher = [f"the launcher cannot be read: {exc}"]
    plan.keys, plan.keyring_unreachable = _keyring_entries()
    url = userdirs.memory_settings(tomlfile.read(userdirs.config_dir() / userdirs.CONFIG_FILE))[
        "backup"
    ]
    pushes = backup.last_pushes(userdirs.state_dir())
    memories = [
        _memory_state("user memory", userdirs.user_memory_dir(), backup.USER_BRANCH, url, pushes)
    ]
    for entry in launcher.registry().list():
        if not entry.path.is_dir():
            continue
        try:
            meta = resolve_meta(entry.path)
        except DiscoveryError:
            meta = None
        own = entry.path.resolve() / STATE_DIR_NAME
        plan.projects.append(
            ProjectPlan(
                entry.name,
                entry.path,
                deinit_project(entry.path, dry_run=True),
                own if own.exists() else None,
            )
        )
        if meta is not None:
            ident = discovery.project_id(entry.path)
            branch = backup.project_branch(ident) if ident else ""
            memories.append(_memory_state(f"project {entry.name}", meta, branch, url, pushes))
    plan.memories = [memory for memory in memories if memory is not None]
    return plan


def _show(plan: Plan) -> None:
    rows: list[tuple[str, str, str]] = [("plan", "this machine", str(p)) for p in plan.machine]
    rows += [("plan", "this machine", line) for line in plan.launcher]
    rows += [
        ("plan", "this machine", f"keyring: {keyring_store.SERVICE}/{name}") for name in plan.keys
    ]
    if plan.keyring_unreachable:
        rows.append(
            ("warn", "this machine", "the system keyring cannot be read: its entries are skipped")
        )
    output.emit(rows)
    for project in plan.projects:
        lines = [
            line
            for line in project.deinit.render()[2:]
            if line.strip().startswith(("remove", "edited"))
        ]
        output.emit([("plan", f"project {project.name}", line.strip()) for line in lines])
        if project.meta is not None:
            output.emit(
                [("plan", f"project {project.name}", f"remove  {project.meta} (its memory)")]
            )
    output.emit(
        [
            ("ok" if memory.backed_up else "error", memory.name, memory.state)
            for memory in plan.memories
        ]
    )
    if plan.keys:
        output.emit([("warn", "keyring", KEYS_LINE.format(count=len(plan.keys)))])
    if plan.unbacked:
        output.emit([("error", "memory", LOST_LINE), ("warn", "memory", BACKUP_HINT)])


def _remove_tree(base: Path, path: Path) -> None:
    if path.exists() or path.is_symlink():
        safefs.remove(base, path)


def _forget_key(name: str) -> bool:
    """Delete one entry; ``False`` when it is still there (or the keyring cannot be reached)."""
    keyring_store.delete(name)
    try:
        return keyring_store.get(name) is None
    except Exception:  # noqa: BLE001
        return False


def _apply(plan: Plan) -> None:
    for project in plan.projects:
        deinit_project(project.root)
        if project.meta is not None:
            _remove_tree(project.root, project.meta)
        output.emit([("ok", f"project {project.name}", "removed what chassis added")])
    try:
        desktop_uninstall()
    except (OSError, RuntimeError) as exc:
        output.emit([("warn", "launcher", f"could not remove it: {exc}")])
    else:
        output.emit([("ok", "launcher", "removed")])
    for name in plan.keys:
        if not _forget_key(name):
            output.emit([("warn", "keyring", f"could not delete {keyring_store.SERVICE}/{name}")])
    if plan.keys:
        output.emit([("ok", "keyring", "saved API keys deleted")])
    for path in plan.machine:
        _remove_tree(path.parent, path)
    output.emit([("ok", "this machine", "config, data and state folders removed")])
    output.emit([("ok", "purge", PROGRAM_HINT)])


def _safe(plan: Plan) -> str | None:
    """Why purge must not run, or ``None``: a chassis folder that is the home or the root."""
    home = Path.home().resolve()
    for path in plan.machine:
        resolved = path.resolve()
        if resolved in (home, Path(resolved.anchor)):
            return f"refusing to remove {path}"
    return None


def _confirmed(args: argparse.Namespace, plan: Plan) -> bool:
    if args.yes:
        if plan.unbacked and not args.force:
            output.emit(
                [
                    (
                        "error",
                        "purge",
                        "not applied: a memory is not backed up; back it up, or pass --yes --force",
                    )
                ]
            )
            return False
        return True
    if not sys.stdin.isatty():
        output.emit(
            [("error", "purge", f"not applied: type `{CONFIRM_WORD}` at a terminal, or pass --yes")]
        )
        return False
    if common.ask(f"Type {CONFIRM_WORD} to delete all of this: ").strip() != CONFIRM_WORD:
        output.emit([("error", "purge", "not applied")])
        return False
    return True


def run(args: argparse.Namespace) -> int:
    plan = build_plan()
    refused = _safe(plan)
    if refused:
        output.emit([("error", "purge", refused)])
        return common.EXIT_ERROR
    if args.dry_run:
        _show(plan)
        output.emit([("ok", "dry run", "nothing was stopped or deleted")])
        return common.EXIT_OK
    if launcher.stop(force=args.force) != common.EXIT_OK:
        output.emit([("error", "purge", "the server is still running: not applied")])
        return common.EXIT_ERROR
    _show(plan)
    if not _confirmed(args, plan):
        return common.EXIT_ERROR
    _apply(plan)
    return common.EXIT_OK
