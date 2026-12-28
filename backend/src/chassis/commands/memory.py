"""``chassis mem``: push, check and the stdio memory server."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from .. import instructions
from ..core.discovery import (
    NOT_A_PROJECT,
    DiscoveryError,
    discover_root,
    resolve_meta,
    state_dir_for,
)
from ..core.gitutil import GitFailed
from ..memory.usermem import UserMemory
from . import common, output

if TYPE_CHECKING:
    from ..memory.backup import Store


def mem_push(args: argparse.Namespace) -> int:
    from ..memory import sync

    targets: list[tuple[str, Path]] = []
    if not args.project:
        targets.append(("user", UserMemory.default().directory))
    if not args.user:
        meta = common.project_meta(args.root)
        if meta is None and args.project:
            raise DiscoveryError(NOT_A_PROJECT)
        if meta is not None:
            targets.append(("project", meta))
    failed = 0
    for name, directory in targets:
        result = sync.push(directory)
        if result["ok"]:
            output.emit([("ok", name, "memory pushed")])
        else:
            failed += 1
            output.emit([("error", name, f"memory not pushed: {result['error']}")])
    return common.EXIT_ERROR if failed else common.EXIT_OK


def _backup_stores() -> list[Store]:
    from ..core import userdirs
    from ..memory import backup
    from ..projects.service import open_registry

    registry = open_registry(userdirs.projects_file())
    return backup.stores(UserMemory.default(), registry.list())


def mem_export(args: argparse.Namespace) -> int:
    """Write every memory (each as its branch) into one ``.bundle`` file."""
    from ..memory import backup

    try:
        written = backup.export_bundle(_backup_stores(), Path(args.file).expanduser())
    except backup.BackupError as exc:
        output.emit([("error", "export", str(exc))])
        return common.EXIT_ERROR
    output.emit([("ok", "export", f"{len(written)} memories written to {args.file}")])
    return common.EXIT_OK


def mem_backups(args: argparse.Namespace) -> int:
    """List what a backup repository or file holds."""
    from ..memory import backup

    try:
        rows = backup.list_backups(args.source)
    except backup.BackupError as exc:
        output.emit([("error", "backups", str(exc))])
        return common.EXIT_ERROR
    for row in rows:
        what = "user memory" if row["kind"] == "user" else f"project {row['name']} ({row['id']})"
        print(f"{what:<48} {row['updated']}")
    output.emit([("ok", "backups", f"{len(rows)} memories found")])
    return common.EXIT_OK


def mem_restore(args: argparse.Namespace) -> int:
    """Restore the user memory and/or the memory of some projects from a backup."""
    from ..core import userdirs
    from ..memory import backup

    if args.all:
        wanted = [row["branch"] for row in backup.list_backups(args.source)]
    else:
        wanted = [backup.USER_BRANCH] if args.user else []
        wanted += [backup.project_branch(ident) for ident in args.project or []]
    if not wanted:
        output.emit([("warn", "restore", "choose what to restore: --user, --project ID or --all")])
        return common.EXIT_USAGE
    from ..projects.service import open_registry

    try:
        done = backup.restore(
            args.source,
            wanted,
            UserMemory.default(),
            userdirs.config_dir() / "config.toml",
            userdirs.state_dir(),
            backup.registered_ids(open_registry(userdirs.projects_file()).list()),
            args.confirm,
        )
    except backup.BackupError as exc:
        output.emit([("error", "restore", str(exc))])
        return common.EXIT_ERROR
    if done["user"]:
        output.emit([("ok", "restore", "user memory restored")])
    for ident in done["projects"]:
        output.emit([("ok", "restore", f"{ident}: offered first when the project is added")])
    for ident in done["already"]:
        output.emit([("ok", "restore", f"{ident}: already on this machine, left as it is")])
    return common.EXIT_OK


def memory_check(args: argparse.Namespace) -> int:
    from ..memory.check import check_directory

    found = []
    if args.scope in (None, "user"):
        found += check_directory(UserMemory.default().directory, "user")
    if args.scope in (None, "project"):
        meta = common.project_meta(args.root)
        if meta is None and args.scope == "project":
            raise DiscoveryError(NOT_A_PROJECT)
        if meta is not None:
            found += check_directory(meta / "memory", "project")
    for item in found:
        where = f"{item['path']}:{item['line']}" if item["line"] else item["path"]
        print(f"{item['scope']:<8} {where}  {item['problem']}")
    summary = f"{len(found)} problem(s) found" if found else "no problems found"
    output.emit([("warn" if found else "ok", "mem", summary)])
    return common.EXIT_ERROR if found else common.EXIT_OK


def mem_mcp(args: argparse.Namespace) -> int:
    from ..memory.mcp import run_stdio

    root: Path | None = None
    if args.meta_dir is None or args.root is not None:
        root = discover_root(args.root)
    if args.meta_dir is not None:
        meta_dir = Path(args.meta_dir).expanduser().resolve()
    else:
        assert root is not None
        found = resolve_meta(root)
        if found is None:
            raise DiscoveryError(NOT_A_PROJECT)
        meta_dir = found
    staging = Path(args.staging).expanduser().resolve() if args.staging else None
    if staging is None and root is not None:
        staging = state_dir_for(root, meta_dir) / "staging.sqlite"
    user = UserMemory.default()
    try:
        user.ensure()
    except GitFailed as exc:
        output.emit([("warn", "mem", f"user memory not ready: {exc}")])
    if root is not None:
        instructions.write(root, meta_dir)
    worktrees = instructions.worktrees_dir(root) if root is not None else None
    run_stdio(meta_dir, staging, root, user, instructions.builtin(worktrees))
    return 0
