"""Project endpoints of the server: the registry, adding a folder, the OS folder dialog."""

from __future__ import annotations

import asyncio
import shutil
import sys
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import HTTPConnection

from ..core.config import AppSettings
from ..core.discovery import DiscoveryError
from ..memory import backup
from . import folderdialog, service
from .errors import ProjectIdTaken, ProjectRestricted, TrustChoiceNeeded
from .hub import Hub
from .schemas import (
    DialogRequest,
    MemoryImportRequest,
    PathRequest,
    ProjectCard,
    RelocateRequest,
    TrustRequest,
)
from .service import (
    AnotherProject,
    CopyRefused,
    InitRefused,
    MemoryHasContent,
    NotAProject,
    NotARepo,
    ProjectNotFound,
    RegistryUnwritable,
)
from .suggestions import suggest_paths

router = APIRouter()


def hub_of(conn: HTTPConnection) -> Hub:
    return cast(Hub, conn.app.state.hub)


def app_settings_of(conn: HTTPConnection) -> AppSettings:
    return cast(AppSettings, conn.app.state.app_settings)


def _refused(exc: InitRefused) -> HTTPException:
    """A 400; a planned refusal also carries its code and parameters so the app can translate."""
    if exc.code is None:
        return HTTPException(status_code=400, detail=str(exc))
    detail = {"code": exc.code, "params": exc.params, "message": str(exc)}
    return HTTPException(status_code=400, detail=detail)


def _discovery_refused(exc: DiscoveryError, status: int) -> HTTPException:
    """A refusal of the project root or its meta, with its code and parameters when it has them."""
    if exc.code:
        detail = {"code": exc.code, "params": exc.params, "message": str(exc)}
        return HTTPException(status_code=status, detail=detail)
    return HTTPException(status_code=status, detail=str(exc))


def _registry_unwritable() -> HTTPException:
    """A 400: the name or path cannot be written in ``projects.toml``."""
    return HTTPException(
        status_code=400,
        detail={
            "code": "REGISTRY_UNWRITABLE",
            "params": {},
            "message": "this name or path cannot be stored in the project list",
        },
    )


def _needs_confirmation(exc: MemoryHasContent) -> HTTPException:
    """A 409: the memory has content; the same request with ``confirm`` replaces it."""
    return HTTPException(
        status_code=409,
        detail={"code": "memory_has_content", "message": str(exc)},
    )


ServerHub = Annotated[Hub, Depends(hub_of)]
ServerSettings = Annotated[AppSettings, Depends(app_settings_of)]


@router.get("/api/projects", response_model=list[ProjectCard], response_model_exclude_unset=True)
async def list_projects(hub: ServerHub) -> list[dict[str, Any]]:
    return await asyncio.to_thread(service.summaries, hub)


@router.get("/api/projects/suggestions")
async def suggestions(hub: ServerHub, settings: ServerSettings) -> list[str]:
    return await asyncio.to_thread(suggest_paths, cast(Path, settings.claude_dir), hub.registry)


@router.post("/api/folder-dialog")
async def folder_dialog(body: DialogRequest | None = None) -> dict[str, Any]:
    """Open the OS folder dialog (``file``: the backup file one) on this machine; ``available``
    false means type the path."""
    try:
        path = await asyncio.to_thread(
            lambda: folderdialog.choose_folder(file=body.file if body else False)
        )
    except folderdialog.NoDialog:
        return {"available": False, "path": None}
    return {"available": True, "path": path}


@router.get("/api/folder-dialog")
async def folder_dialog_available() -> dict[str, bool]:
    return {"available": folderdialog.build_command(sys.platform, shutil.which) is not None}


@router.post("/api/projects/init-plan")
async def init_plan(body: PathRequest, hub: ServerHub) -> dict[str, Any]:
    try:
        return await service.plan(body, hub.registry)
    except NotARepo as exc:  # 409: the page may offer "git init here" (``new_repo``)
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except InitRefused as exc:
        raise _refused(exc) from None


@router.post("/api/projects", status_code=201)
async def add_project(body: PathRequest, hub: ServerHub) -> dict[str, Any]:
    try:
        return await service.add(hub, body)
    except NotARepo as exc:  # 409: the page may offer "git init here" (``new_repo``)
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except InitRefused as exc:
        raise _refused(exc) from None
    except DiscoveryError as exc:
        raise _discovery_refused(exc, 400) from None
    except TrustChoiceNeeded:
        raise HTTPException(status_code=400, detail={"code": "TRUST_CHOICE_NEEDED"}) from None
    except MemoryHasContent as exc:
        raise _needs_confirmation(exc) from None
    except CopyRefused as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except backup.BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except ProjectIdTaken as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except RegistryUnwritable:
        raise _registry_unwritable() from None


@router.patch("/api/projects/{ident}")
async def relocate(ident: str, body: RelocateRequest, hub: ServerHub) -> dict[str, Any]:
    try:
        return await service.relocate(hub, ident, body.path)
    except NotAProject:
        raise HTTPException(status_code=400, detail="not a chassis project") from None
    except AnotherProject as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except DiscoveryError as exc:
        raise _discovery_refused(exc, 409) from None
    except RegistryUnwritable:
        raise _registry_unwritable() from None
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None


@router.get("/api/projects/{ident}/trust-items")
async def trust_items_of(ident: str, hub: ServerHub) -> list[dict[str, Any]]:
    """What the person would trust here, for the confirmation dialog."""
    try:
        return await asyncio.to_thread(service.trust_items_of, hub, ident)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None


@router.post("/api/projects/{ident}/trust", response_model=ProjectCard)
async def set_trust(ident: str, body: TrustRequest, hub: ServerHub) -> dict[str, Any]:
    """Trusted or Restricted, recorded outside the repo; trusting accepts the checks."""
    try:
        return await asyncio.to_thread(service.set_trust, hub, ident, body.trusted)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None


@router.post("/api/projects/{ident}/checks/accept", response_model=ProjectCard)
async def accept_checks(ident: str, hub: ServerHub) -> dict[str, Any]:
    """Accept the checks as they are now; a restricted project's checks never run."""
    try:
        return await asyncio.to_thread(service.accept_checks, hub, ident)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None
    except ProjectRestricted:
        raise HTTPException(status_code=409, detail={"code": "PROJECT_RESTRICTED"}) from None
    except NotAProject:
        raise HTTPException(status_code=400, detail="not a chassis project") from None


@router.delete("/api/projects/{ident}")
def remove_project(ident: str, hub: ServerHub) -> dict[str, str]:
    try:
        service.remove(hub, hub.registry, ident)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None
    return {"status": "removed"}


@router.post("/api/projects/{ident}/memory-import")
async def import_memory(ident: str, body: MemoryImportRequest, hub: ServerHub) -> dict[str, Any]:
    """Replace this project's memory with a branch of the backup repository."""
    try:
        return await service.import_memory(hub, ident, body.branch, body.confirm)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="unknown project") from None
    except NotAProject:
        raise HTTPException(status_code=400, detail="not a chassis project") from None
    except MemoryHasContent as exc:
        raise _needs_confirmation(exc) from None
    except backup.BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except ProjectIdTaken as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
