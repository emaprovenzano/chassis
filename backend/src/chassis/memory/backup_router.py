"""The memory backup: its status, push, export and restore."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import HTTPConnection
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from ..core import safefs, tomlfile, userdirs
from ..core.config import AppSettings
from . import backup
from . import user_service as service
from .user_router import ConfigFile, ServerHub, User

router = APIRouter()


def state_dir(conn: HTTPConnection) -> Path:
    settings: AppSettings = conn.app.state.app_settings
    return backup.state_of(settings)


StateDir = Annotated[Path, Depends(state_dir)]


def _refused(exc: backup.BackupError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _needs_confirmation(exc: backup.MemoryHasContent) -> HTTPException:
    """A 409: the user memory has content; the same request with ``confirm`` replaces it."""
    return HTTPException(
        status_code=409,
        detail={"code": "memory_has_content", "message": str(exc)},
    )


@router.get("/api/memory-backup")
async def get_backup(
    hub: ServerHub, user: User, config: ConfigFile, state: StateDir
) -> dict[str, Any]:
    return await asyncio.to_thread(service.backup_status, hub, user, config, state)


@router.post("/api/memory-backup/push")
async def push_backup(
    hub: ServerHub, user: User, config: ConfigFile, state: StateDir
) -> list[dict[str, Any]]:
    """Push every memory to its branch of the backup repository (one row per memory)."""
    try:
        return await asyncio.to_thread(service.backup_push, hub, user, config, state)
    except backup.BackupError as exc:
        raise _refused(exc) from None


class SourceRequest(BaseModel):
    source: str


class RestoreRequest(BaseModel):
    source: str
    branches: list[str]
    #: Replace a user memory that has content of its own (it is kept as a before-import branch).
    confirm: bool = False


@router.post("/api/memory-backup/check")
async def check_backup(body: SourceRequest) -> dict[str, Any]:
    """Whether the backup repository answers with the user's git login: ``ok`` or a ``reason``."""
    return await asyncio.to_thread(backup.check_reachable, body.source)


@router.get("/api/memory-backup/ssh-key")
async def ssh_key() -> dict[str, bool]:
    """Whether an SSH key is usable on this machine (presence only), for the SSH hint."""
    return {"present": await asyncio.to_thread(backup.ssh_key_present)}


@router.post("/api/memory-backup/list")
async def list_backups(body: SourceRequest, user: User) -> list[dict[str, Any]]:
    """What a backup repository (address) or file (path on this machine) holds."""
    try:
        return await asyncio.to_thread(backup.list_backups, body.source, user)
    except backup.BackupError as exc:
        raise _refused(exc) from None


@router.post("/api/memory-backup/restore")
async def restore_backup(
    body: RestoreRequest, hub: ServerHub, user: User, config: ConfigFile, state: StateDir
) -> dict[str, Any]:
    """Restore the chosen branches: the user memory now (only into one with chassis's own files),
    projects when they are added."""
    try:
        return await asyncio.to_thread(
            backup.restore,
            body.source,
            body.branches,
            user,
            config,
            state,
            backup.registered_ids(hub.registry.list()),
            body.confirm,
        )
    except backup.MemoryHasContent as exc:
        raise _needs_confirmation(exc) from None
    except backup.BackupError as exc:
        raise _refused(exc) from None


@router.get("/api/memory-backup/export")
async def export_backup(hub: ServerHub, user: User, config: ConfigFile) -> FileResponse:
    """Download the backup file: every memory, each as its branch."""
    work = Path(tempfile.mkdtemp(prefix="chassis-download-"))
    try:
        items = backup.stores(user, hub.registry.list())
        await asyncio.to_thread(backup.export_bundle, items, work / backup.BUNDLE_NAME)
    except backup.BackupError as exc:
        safefs.rmtree(work, ignore_errors=True)
        raise _refused(exc) from None
    return FileResponse(
        work / backup.BUNDLE_NAME,
        media_type="application/octet-stream",
        filename=backup.download_name(userdirs.user_name(tomlfile.read(config))),
        background=BackgroundTask(safefs.rmtree, work, ignore_errors=True),
    )
