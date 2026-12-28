"""User memory (it belongs to the person, not to a project) and the sync of the memory repos."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..core.config import AppSettings
from ..core.userdirs import CONFIG_FILE
from ..projects.hub import Hub
from ..projects.service import ProjectNotFound
from . import history as history_mod
from . import sync as memory_sync
from . import user_service as service
from .service import Rejected
from .usermem import UserMemory

router = APIRouter()


def user_memory(conn: HTTPConnection) -> UserMemory:
    return cast(UserMemory, conn.app.state.user_memory)


User = Annotated[UserMemory, Depends(user_memory)]


def hub_of(conn: HTTPConnection) -> Hub:
    return cast(Hub, conn.app.state.hub)


def config_file(conn: HTTPConnection) -> Path:
    settings: AppSettings = conn.app.state.app_settings
    return cast(Path, settings.config_dir) / CONFIG_FILE


ServerHub = Annotated[Hub, Depends(hub_of)]
ConfigFile = Annotated[Path, Depends(config_file)]


class UserWrite(BaseModel):
    path: str
    content: str
    version: str


class PushRequest(BaseModel):
    target: str = "user"


def _missing(exc: service.UserMemoryMissing) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


@router.get("/api/user-memory")
def user_listing(user: User) -> dict[str, Any]:
    return service.listing(user)


@router.get("/api/user-memory/external")
def user_external(user: User) -> dict[str, Any]:
    return service.external(user)


@router.get("/api/user-memory/file")
def user_file(path: str, user: User) -> dict[str, Any]:
    try:
        return service.read_file(user, path)
    except service.UserMemoryMissing as exc:
        raise _missing(exc) from None
    except Rejected as exc:
        status = 404 if exc.code == "not_found" else 400
        raise HTTPException(status_code=status, detail=exc.code) from None


@router.put("/api/user-memory/file")
def user_write(body: UserWrite, user: User) -> dict[str, Any]:
    try:
        return service.write_file(user, body.path, body.content, body.version)
    except service.UserMemoryMissing as exc:
        raise _missing(exc) from None
    except Rejected as exc:
        status = 409 if exc.code == "conflict" else 400
        raise HTTPException(status_code=status, detail=exc.payload()) from None


@router.get("/api/user-memory/history")
def user_history(user: User, limit: int = 50) -> list[dict[str, Any]]:
    try:
        return service.history(user, limit)
    except service.UserMemoryMissing as exc:
        raise _missing(exc) from None


@router.post("/api/user-memory/history/{sha}/undo", status_code=201)
def user_undo(sha: str, user: User) -> Any:
    try:
        return service.undo(user, sha)
    except service.UserMemoryMissing as exc:
        raise _missing(exc) from None
    except history_mod.UndoError as exc:
        if exc.status == 400:
            raise HTTPException(status_code=400, detail=exc.detail) from None
        return JSONResponse(
            status_code=exc.status, content={"code": exc.code, "detail": exc.detail}
        )


@router.get("/api/user-memory/proposals")
def proposals(user: User) -> list[dict[str, Any]]:
    return service.proposals(user)


@router.post("/api/user-memory/proposals/{proposal_id}/confirm")
def confirm_proposal(proposal_id: int, user: User) -> dict[str, Any]:
    try:
        return service.confirm_proposal(user, proposal_id)
    except Rejected as exc:
        status = 404 if exc.code == "not_found" else 409
        raise HTTPException(status_code=status, detail=exc.payload()) from None


@router.post("/api/user-memory/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int, user: User) -> dict[str, str]:
    try:
        service.reject_proposal(user, proposal_id)
    except Rejected:
        raise HTTPException(status_code=404, detail="no such pending proposal") from None
    return {"status": "rejected"}


@router.get("/api/memory-sync")
async def get_sync(hub: ServerHub, user: User, config: ConfigFile) -> dict[str, Any]:
    return await asyncio.to_thread(service.sync_overview, hub, user, config)


def _sync_target(hub: Hub, user: UserMemory, target: str, nothing: str) -> Path:
    try:
        return service.sync_directory(hub, user, target)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None
    except service.NothingToSync:
        raise HTTPException(status_code=404, detail=nothing) from None


@router.post("/api/memory-sync/fetch")
async def fetch_sync(body: PushRequest, hub: ServerHub, user: User) -> dict[str, Any]:
    """Fetch the remote and count the commits to send and to receive (10 s, never raises)."""
    directory = _sync_target(hub, user, body.target, "nothing to fetch")
    return await asyncio.to_thread(memory_sync.fetch, directory)


@router.post("/api/memory-sync/push")
async def push_sync(body: PushRequest, hub: ServerHub, user: User) -> dict[str, Any]:
    directory = _sync_target(hub, user, body.target, "nothing to push")
    lock = service.sync_lock(user, body.target, directory)
    return await asyncio.to_thread(memory_sync.push, directory, lock)
