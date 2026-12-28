"""What the user-memory and memory-sync endpoints do (the person's memory, global to the server)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import tomlfile, userdirs
from ..core.discovery import state_dir_for
from ..projects.hub import Hub
from ..projects.service import meta_dir, meta_dirs
from . import backup
from . import history as history_mod
from . import sync as memory_sync
from .errors import StoreError
from .parser import parse_facts, split_frontmatter
from .service import Rejected, external_view
from .usermem import UserMemory


class UserMemoryMissing(LookupError):
    """The user's memory repo was not created yet."""


def need_user(user: UserMemory) -> UserMemory:
    if not user.exists():
        raise UserMemoryMissing("user memory not created yet")
    return user


def external(user: UserMemory) -> dict[str, Any]:
    """Outside edits of the user's memory (see ``service.external_view``)."""
    if not user.exists():
        return {"edits": [], "refused": []}
    return external_view(user.store)


def listing(user: UserMemory) -> dict[str, Any]:
    if user.exists():
        user.store.capture_external()
    files = []
    for item in user.store.list() if user.exists() else []:
        meta, _, _ = split_frontmatter((user.directory / item["path"]).read_text("utf-8"))
        aliases = meta.get("aliases")
        files.append(
            {**item, "aliases": aliases if isinstance(aliases, list) else [], "scope": "user"}
        )
    return {
        "root": str(user.directory),
        "exists": user.exists(),
        "files": files,
        "pending": len(user.proposals.list("pending")) if user.exists() else 0,
        "sync": memory_sync.status(user.directory) if user.exists() else None,
    }


def read_file(user: UserMemory, path: str) -> dict[str, Any]:
    """The parsed file; ``StoreError`` when it is missing or refused."""
    try:
        data = need_user(user).store.read(path)
    except StoreError as exc:
        raise Rejected(exc) from exc
    text = (user.directory / data["path"]).read_text(encoding="utf-8", errors="replace")
    _, _, first = split_frontmatter(text)
    return {**data, "facts": parse_facts(data["body"], first), "scope": "user"}


def write_file(user: UserMemory, path: str, content: str, version: str) -> dict[str, Any]:
    """The person editing their own memory: a direct write; ``Rejected`` when it is refused."""
    try:
        return need_user(user).store.write(path, content, version, confirmed=True)
    except StoreError as exc:
        raise Rejected(exc) from exc


def confirm_proposal(user: UserMemory, proposal_id: int) -> dict[str, Any]:
    try:
        return user.confirm(proposal_id)
    except StoreError as exc:
        raise Rejected(exc) from exc


def reject_proposal(user: UserMemory, proposal_id: int) -> None:
    try:
        user.reject(proposal_id)
    except StoreError as exc:
        raise Rejected(exc) from exc


def history(user: UserMemory, limit: int) -> list[dict[str, Any]]:
    need_user(user)
    return history_mod.history(user.directory, max(1, min(limit, 500)), {}, "")


def undo(user: UserMemory, sha: str) -> Any:
    need_user(user)
    return history_mod.undo(user.directory, sha, user.store.lock_path, "")


def proposals(user: UserMemory) -> list[dict[str, Any]]:
    return user.pending() if user.exists() else []


# --- sync of the memory repos ---


def sync_overview(hub: Hub, user: UserMemory, config_file: Path) -> dict[str, Any]:
    projects = {ident: memory_sync.status(meta) for ident, meta in meta_dirs(hub).items()}
    prefs = userdirs.memory_settings(tomlfile.read(config_file))
    return {
        "user": memory_sync.status(user.directory) if user.exists() else None,
        "push": prefs["push"],
        #: The backup repository: when set, a store without its own remote is still saved.
        "backup": prefs["backup"],
        "projects": projects,
    }


class NothingToSync(LookupError):
    """The target has no memory repo to fetch or push."""


def sync_directory(hub: Hub, user: UserMemory, target: str) -> Path:
    """The repo of ``user`` or of a project id; ``ProjectNotFound`` / ``NothingToSync``."""
    directory: Path | None
    if target == "user":
        directory = user.directory if user.exists() else None
    else:
        directory = meta_dir(hub, target)
    if directory is None:
        raise NothingToSync(target)
    return directory


def sync_lock(user: UserMemory, target: str, directory: Path) -> Path:
    """The memory lock of the repo a sync works on (a rebase must not interleave with a write)."""
    if target == "user":
        return user.store.lock_path
    return state_dir_for(None, directory) / history_mod.LOCK_FILE


# --- the backup repository ---


def backup_status(hub: Hub, user: UserMemory, config_file: Path, state_dir: Path) -> dict[str, Any]:
    """The backup settings, each store's last push and unsent commits, and the projects waiting."""
    config = tomlfile.read(config_file)
    prefs = userdirs.memory_settings(config)
    url = prefs["backup"]
    entries = hub.registry.list()
    here = backup.registered_ids(entries)
    items = backup.stores(user, entries)
    backup.attach(items, url)
    pushed = backup.last_pushes(state_dir)
    rows = [
        {
            "branch": item.branch,
            "name": item.name,
            "unpushed": memory_sync.unpushed(item.directory, backup.BACKUP_REMOTE, item.branch),
            "last_push": pushed.get(item.branch),
            "diverged": memory_sync.noted(item.directory, backup.BACKUP_REMOTE).get("diverged"),
        }
        for item in items
    ]
    return {
        "backup": url,
        "backup_dir": prefs["backup_dir"],
        #: What the exported file would be called now (the download uses the same function).
        "export_name": backup.download_name(userdirs.user_name(config)),
        "stores": rows if url else [],
        #: The project ids already on this machine: a backup branch with one of them is not offered.
        "registered": sorted(here),
        # a waiting memory whose project has since been registered is not waiting any more
        "restorable": [item for item in backup.restorables(state_dir) if item["id"] not in here],
    }


def backup_push(
    hub: Hub, user: UserMemory, config_file: Path, state_dir: Path
) -> list[dict[str, Any]]:
    """Push every memory to its branch of the backup repository (``BackupError`` without one)."""
    url = userdirs.backup_url(config_file)
    if not url:
        raise backup.BackupError("no backup repository set")
    return backup.push_all(backup.stores(user, hub.registry.list()), url, state_dir)
