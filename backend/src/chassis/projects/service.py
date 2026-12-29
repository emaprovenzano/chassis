"""What the project endpoints do: plan, add, relocate and remove a project."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core import discovery, projectconf, safefs, userdirs
from ..core.discovery import DiscoveryError, resolve_meta
from ..gather.scan import root_has_material
from ..gather.service import context_written
from ..init import (
    InitPlan,
    InitRefused,
    NotARepo,
    conventions,
    init_project,
    plan_init,
    write_identity,
)
from ..memory import autosync, backup, history
from .errors import CopiedProject, ProjectIdTaken, ProjectNotFound, TrustChoiceNeeded
from .hub import Hub
from .repository import (
    ProjectEntry as ProjectEntry,  # re-exported: the domain's public handles
)
from .repository import (
    ProjectRegistry as ProjectRegistry,
)
from .repository import (
    RegistryUnwritable as RegistryUnwritable,
)
from .repository import (
    display_name,
    memory_id_of,
)
from .schemas import PathRequest


class NotAProject(ValueError):
    """The folder is not a chassis project."""


class MemoryHasContent(ValueError):
    """The project memory holds content: replacing it needs an explicit confirmation."""


class AnotherProject(ValueError):
    """Relocating a project must land on the same project's memory, never another one's."""


class CopyRefused(ValueError):
    """A copied folder becomes a new project only with a name of its own and a yes."""


def meta_of(entry: ProjectEntry) -> Path | None:
    """The meta folder of a registered project, or ``None`` when it cannot be found."""
    try:
        meta = resolve_meta(entry.path)
    except DiscoveryError:
        return None
    return meta if meta is not None and meta.is_dir() else None


def meta_dirs(hub: Hub) -> dict[str, Path]:
    """The meta folder of every registered project that has one, by project id."""
    found = ((entry.id, meta_of(entry)) for entry in hub.registry.list())
    return {ident: meta for ident, meta in found if meta is not None}


def meta_dir(hub: Hub, ident: str) -> Path | None:
    """The meta folder of one project (``ProjectNotFound`` when unknown), or ``None``."""
    return meta_of(hub.registry.get(ident))


def open_registry(path: Path) -> ProjectRegistry:
    """The registry stored in the file at *path*."""
    return ProjectRegistry(path)


def has_memory(meta: Path) -> bool:
    """The folder has a memory: ``.chassis`` is a directory with at least one entry."""
    return meta.is_dir() and any(meta.iterdir())


def has_content(meta: Path) -> bool:
    """The memory holds more than its empty templates: replacing it needs the person's yes.

    A memory that is not a git repository yet counts as content too.
    """
    return meta.is_dir() and (context_written(meta) or not backup.only_chassis_commits(meta))


def existing_root(path: Path) -> Path | None:
    """The root of a project that already is there (the plan's ``repair``), or ``None``."""
    try:
        return discovery.discover_root(None, {}, path)
    except DiscoveryError:
        return None


def existing_meta(root: Path) -> Path:
    """The meta folder of a project that already exists (the one ``plan_init`` reads)."""
    return resolve_meta(root) or root / discovery.STATE_DIR_NAME


def _checks(body: PathRequest) -> list[projectconf.Check] | None:
    if body.checks is None:
        return None
    return [projectconf.Check(c.repo, c.cmd) for c in body.checks]


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix() or "."
    except ValueError:
        return str(path)


TRUST_PATHS = (
    "CLAUDE.md",
    "CLAUDE.local.md",
    "AGENTS.md",
    "GEMINI.md",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/agents",
    ".claude/commands",
    ".claude/hooks",
    ".claude/rules",
    ".claude/skills",
    ".mcp.json",
    "opencode.json",
    "opencode.jsonc",
    ".opencode",
    ".codex",
    ".gemini",
    ".agents",
)


def trust_items(root: Path) -> list[dict[str, Any]]:
    """What the person is trusting in *root*, read before ``init`` writes anything.

    Every agent file or folder that already exists, as a relative path, plus the checks of the
    folder's own ``.chassis/chassis.toml``. Empty is still a question: the list is shown.
    """
    items: list[dict[str, Any]] = [
        {"kind": "file", "path": relative} for relative in TRUST_PATHS if (root / relative).exists()
    ]
    conf = projectconf.read(root / discovery.STATE_DIR_NAME)
    items.extend({"kind": "check", "repo": c.repo, "cmd": c.cmd} for c in conf.checks)
    return items


def plan_json(plan: InitPlan) -> dict[str, Any]:
    root = plan.root
    return {
        "needs_conventions": not plan.conf.git and not plan.conf.checks and not plan.repair,
        "defaults_git": conventions.effective_defaults(),
        "suggested_checks": [
            {"repo": c.repo, "cmd": c.cmd} for c in conventions.suggest_checks(plan.root)
        ],
        "conf": {
            "git": plan.conf.git,
            "checks": [{"repo": c.repo, "cmd": c.cmd} for c in plan.conf.checks],
        },
        "root": str(root),
        "meta": str(plan.meta),
        "repair": plan.repair,
        "broad": plan.broad,
        "trust_items": trust_items(root),
        "warnings": [{"code": w.code, "params": w.params, "text": str(w)} for w in plan.warnings],
        "steps": [
            {"action": s.action, "path": _relative(s.path, root), "note": s.note}
            for s in plan.steps
        ],
        "changes": len(plan.changes),
        "has_material": root.is_dir() and root_has_material(root),
        "has_memory": has_memory(plan.meta),
        # The folder already has a memory: "None" in the import menu keeps it, a chosen branch
        # replaces it, and only one with content asks for the explicit confirmation.
        "memory_has_content": has_memory(plan.meta) and has_content(plan.meta),
    }


async def plan(body: PathRequest, registry: ProjectRegistry) -> dict[str, Any]:
    """What adding the folder would do (``InitRefused`` when it must not be added).

    ``already_registered`` is the project (id, name) when the folder is that project; ``copy_of``
    is the project whose memory the folder carries while its own folder is still there. Reading
    the registry here never writes it.
    """
    result = await asyncio.to_thread(
        lambda: plan_init(
            Path(body.path),
            git=body.git,
            checks=_checks(body),
            new_repo=body.new_repo,
        )
    )
    found = registry.find(result.root)
    same = found.entry if found is not None and found.kind == "same" else None
    copy = found.entry if found is not None and found.kind == "copy" else None
    return {
        **plan_json(result),
        "already_registered": None if same is None else {"id": same.id, "name": same.name},
        "copy_of": None if copy is None else {"id": copy.id, "name": copy.name},
    }


def config_file(hub: Hub) -> Path:
    """The user's ``config.toml``: the settings of the machine, the backup repository among them."""
    return Path(hub.app_settings.config_dir or userdirs.config_dir()) / userdirs.CONFIG_FILE


def memory_sources(hub: Hub, branch: str) -> list[str]:
    """Where *branch* may come from: its waiting memory's own source first, then the backup.

    A project restored from a ``.bundle`` file in the onboarding's memory step waits with that
    file as its source: it is importable with no backup repository set.
    """
    ident = branch.removeprefix(backup.PROJECT_PREFIX)
    waiting = [
        item["source"]
        for item in backup.restorables(backup.state_of(hub.app_settings))
        if item["id"] == ident
    ]
    configured = userdirs.backup_url(config_file(hub))
    return [*waiting, *([configured] if configured else [])]


def chosen_memory(
    sources: list[str], branch: str, registry: ProjectRegistry, own: str | None = None
) -> tuple[str, dict[str, str]]:
    """The source and row of *branch*: the first source that has it, never another project's id.

    *own* is the memory id of the project being added or imported into: its own branch is its
    memory coming back from the backup, while the id of any other registered project is refused.
    """
    for source in sources:
        try:
            rows = backup.list_backups(source)
        except backup.BackupError:
            continue
        found = next((row for row in rows if row["branch"] == branch), None)
        if found is None:
            continue
        if found["id"] != own and found["id"] in backup.registered_ids(registry.list()):
            raise backup.BackupError(f"{found['name'] or found['id']} is already on this machine")
        return source, found
    raise backup.BackupError(f"not in the backup: {branch}")


def import_source(hub: Hub, meta: Path, branch: str, confirm: bool) -> tuple[str, bool]:
    """The source of *branch* for the memory in *meta*, and whether the current one is kept.

    Every check that can refuse runs here, before the add writes the registry: no backup
    repository, a branch the backup does not have, another registered project's memory, content
    without the person's confirmation.
    """
    sources = memory_sources(hub, branch)
    if not sources:
        raise backup.BackupError("no backup repository set")
    content = has_content(meta)
    if content and not confirm:
        raise MemoryHasContent("this memory has content: confirm to replace it")
    own = discovery.project_id(meta.resolve().parent) if meta.is_dir() else None
    source, _ = chosen_memory(sources, branch, hub.registry, own)
    return source, content


def _refuse_taken_id(registry: ProjectRegistry, own: str) -> Callable[[str], None]:
    """A ``check_id`` for an import: another registered project's id is refused."""

    def check(memory_id: str) -> None:
        taken = next(
            (
                entry
                for entry in registry.list()
                if entry.id != own and memory_id_of(entry) == memory_id
            ),
            None,
        )
        if taken is not None:
            raise ProjectIdTaken(taken.name)

    return check


def replace_memory(
    hub: Hub, entry: ProjectEntry, branch: str, source: str, keep_current: bool
) -> dict[str, Any]:
    """Import *branch* of *source* into the project's memory (already checked) and record its id.

    With *keep_current* the memory stays as ``before-import-<YYYYMMDD-HHMM>`` first.
    """
    meta = meta_of(entry)
    if meta is None:
        raise NotAProject(str(entry.path))
    imported = backup.import_branch(
        source,
        branch,
        meta,
        keep_current,
        backup.state_of(hub.app_settings),
        _refuse_taken_id(hub.registry, entry.id),
    )
    if imported != entry.memory_id:
        entry = hub.registry.set_memory_id(entry.id, imported)
    return hub.summary(entry)


def schedule_backup(hub: Hub, entry: ProjectEntry) -> None:
    """Ask for the backup push of an added project that the backup has no branch for.

    A folder added or repaired with a memory of its own commits nothing, so no memory write ever
    asks for its branch.
    """
    url = userdirs.backup_url(config_file(hub))
    meta = meta_of(entry)
    if not url or meta is None or not (meta / ".git").exists():
        return
    branch = backup.branch_of("project", meta)
    if branch is None:
        return
    lock = discovery.state_dir_for(entry.path, meta) / history.LOCK_FILE
    autosync.schedule_missing(meta, lock, url, branch)


def copy_of_project(hub: Hub, root: Path) -> ProjectEntry | None:
    """The registered project this folder is a copy of, or ``None``."""
    found = hub.registry.find(root)
    return found.entry if found is not None and found.kind == "copy" else None


def copy_name(hub: Hub, root: Path, name: str | None, confirmed: bool) -> str | None:
    """The name a copied folder will take, checked before anything is written.

    ``None`` when the folder is not a copy. A copy needs the person's yes and a name no
    registered project has: nothing is written by the checks.
    """
    if copy_of_project(hub, root) is None:
        return None
    if not confirmed:
        raise CopyRefused("a copied folder becomes a new project only with your confirmation")
    label = (name or "").strip()
    if not label:
        raise CopyRefused("the copy needs a name of its own")
    taken = {entry.name.casefold() for entry in hub.registry.list()}
    if label.casefold() in taken:
        raise CopyRefused(f"a project called {label} is already on this machine")
    return label


def adopt_copy(hub: Hub, root: Path, meta: Path, label: str) -> ProjectEntry:
    """Make a copied folder a project of its own: new id and name, no session history.

    The memory id is a new uuid, as ``chassis init`` gives a project (``init/apply.py``); the
    registry entry keeps its slug id. It keys the backup branch; notes, context and instructions
    stay.
    """
    write_identity(root, meta, str(uuid.uuid4()), label)
    sessions = meta / "history" / "sessions"
    if sessions.is_dir():
        for child in sessions.iterdir():
            safefs.remove(meta, child)
    return hub.registry.add(root)


async def add(hub: Hub, body: PathRequest) -> dict[str, Any]:
    """Add the folder; a chosen memory replaces a new ``.chassis/`` or, when the folder already
    has a memory, is imported with the Settings rules (confirmation, ``before-import`` branch).

    A copied folder becomes a new project: a name of its own, a new id in its ``chassis.toml``,
    and no session history.
    """
    path = Path(body.path)
    here = await asyncio.to_thread(existing_root, path)
    if await asyncio.to_thread(discovery.linked_meta, here or path):
        raise DiscoveryError(discovery.META_LINK, "META_LINK")
    known = await asyncio.to_thread(hub.registry.find, here or path)
    # Adding a registered project again keeps its trust: nothing is asked and nothing changes.
    already = known is not None and known.kind == "same"
    if not already and body.trusted is None:
        raise TrustChoiceNeeded("choose whether you trust this folder")
    meta = path / discovery.STATE_DIR_NAME if here is None else existing_meta(here)
    # Read before init_project writes: a folder with a `.chassis/` already has its memory.
    had_memory = await asyncio.to_thread(has_memory, meta)
    label = await asyncio.to_thread(copy_name, hub, here or path, body.name, body.copy_confirmed)
    chosen = None
    if body.restore:
        # Every check that can refuse runs before the registry is written: a refused add leaves
        # no registered project.
        chosen = await asyncio.to_thread(import_source, hub, meta, body.restore, body.confirm)

    def work() -> ProjectEntry:
        if body.restore and chosen is not None and not had_memory:
            # The chosen memory takes the place of the new skeleton.
            source, _ = chosen
            backup.restore_branch(source, body.restore, meta, backup.state_of(hub.app_settings))
        result = init_project(
            path,
            allow_broad=body.allow_broad,
            git=body.git,
            checks=_checks(body),
            new_repo=body.new_repo,
        )
        if label is not None:
            return adopt_copy(hub, result.root, meta, label)
        return hub.registry.add(result.root)

    entry = await asyncio.to_thread(work)
    if not already:
        meta_now = Path(entry.path) / discovery.STATE_DIR_NAME
        accepted = (
            projectconf.checks_hash(projectconf.read(meta_now).checks) if body.trusted else None
        )
        entry = hub.registry.set_trust(entry.id, bool(body.trusted), accepted)
    if body.restore and chosen is not None and had_memory:
        # The memory is already there: the one import of Settings, never restore_branch.
        source, keep_current = chosen
        result = await asyncio.to_thread(
            replace_memory, hub, entry, body.restore, source, keep_current
        )
    else:
        result = await asyncio.to_thread(hub.summary, entry)
    await asyncio.to_thread(schedule_backup, hub, entry)
    return result


async def import_memory(hub: Hub, ident: str, branch: str, confirm: bool) -> dict[str, Any]:
    """Replace this project's memory with *branch* of the backup repository.

    A memory still on empty templates is replaced at once; one with content only with *confirm*,
    and then it stays as ``before-import-<YYYYMMDD-HHMM>``. The project keeps the imported id.
    A branch restored from a ``.bundle`` file is taken from that file (its waiting source).
    """
    entry = hub.registry.get(ident)  # ProjectNotFound
    meta = meta_of(entry)
    if meta is None:
        raise NotAProject(str(entry.path))
    source, keep_current = await asyncio.to_thread(import_source, hub, meta, branch, confirm)
    return await asyncio.to_thread(replace_memory, hub, entry, branch, source, keep_current)


async def relocate(hub: Hub, ident: str, path: str) -> dict[str, Any]:
    target = Path(path).expanduser()
    meta = resolve_meta(target)  # DiscoveryError(EMBEDDED_GITDIR) when .chassis is a git directory
    if meta is None:
        raise NotAProject(path)
    entry = hub.registry.get(ident)  # ProjectNotFound when unknown
    found = discovery.project_id(target)
    if found is not None and memory_id_of(entry) is not None and found != memory_id_of(entry):
        raise AnotherProject(f"this folder is another project: {display_name(target)}")
    entry = hub.registry.relocate(ident, target)
    hub.forget(ident)
    return await asyncio.to_thread(hub.summary, entry)


def trust_items_of(hub: Hub, ident: str) -> list[dict[str, Any]]:
    """What trusting this registered project would cover, for the confirmation."""
    entry = hub.registry.get(ident)  # ProjectNotFound
    return trust_items(entry.path)


def set_trust(hub: Hub, ident: str, trusted: bool) -> dict[str, Any]:
    """Store the trust choice; trusting also accepts the checks as they are now."""
    entry = hub.registry.get(ident)  # ProjectNotFound
    meta = meta_of(entry)
    accepted = projectconf.checks_hash(projectconf.read(meta).checks) if trusted and meta else None
    entry = hub.registry.set_trust(ident, trusted, accepted)
    hub.forget(ident)
    return hub.summary(entry)


def accept_checks(hub: Hub, ident: str) -> dict[str, Any]:
    """Record the checks as accepted; a restricted project cannot accept them."""
    entry = hub.registry.get(ident)  # ProjectNotFound
    meta = meta_of(entry)
    if meta is None:
        raise NotAProject(str(entry.path))
    entry = hub.registry.accept_checks(
        ident, projectconf.checks_hash(projectconf.read(meta).checks)
    )
    hub.forget(ident)
    return hub.summary(entry)


def remove(hub: Hub, registry: ProjectRegistry, ident: str) -> None:
    registry.remove(ident)  # ProjectNotFound when unknown
    hub.forget(ident)


def summaries(hub: Hub) -> list[dict[str, Any]]:
    return [hub.summary(entry) for entry in hub.registry.list()]


__all__ = [
    "InitRefused",
    "NotARepo",
    "NotAProject",
    "CopyRefused",
    "CopiedProject",
    "ProjectNotFound",
]
