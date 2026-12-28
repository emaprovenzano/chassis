"""The server's own endpoints: health, who the user is, app-level settings, shutdown."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse

from ..core.config import AppSettings
from ..core.userdirs import CONFIG_FILE, load_user_config, user_name
from ..memory.backup import state_of
from ..memory.usermem import UserMemory
from ..projects.hub import Hub
from . import service
from .schemas import AppSettingsUpdate, EditorEntry, Health

router = APIRouter()


def hub_of(conn: HTTPConnection) -> Hub:
    return cast(Hub, conn.app.state.hub)


def config_file(conn: HTTPConnection) -> Path:
    settings: AppSettings = conn.app.state.app_settings
    return cast(Path, settings.config_dir) / CONFIG_FILE


def user_memory(conn: HTTPConnection) -> UserMemory:
    return cast(UserMemory, conn.app.state.user_memory)


ServerHub = Annotated[Hub, Depends(hub_of)]
ConfigFile = Annotated[Path, Depends(config_file)]


@router.get("/api/health", response_model=Health)
def health(hub: ServerHub) -> Health:
    return Health(status="ok", projects=len(hub.registry.list()))


@router.get("/api/me")
def me(config: ConfigFile) -> dict[str, str]:
    return {"name": user_name(load_user_config(config))}


@router.get("/api/app-settings")
def get_app_settings(
    config: ConfigFile, hub: ServerHub, user: Annotated[UserMemory, Depends(user_memory)]
) -> dict[str, Any]:
    return service.view(config, hub, user)


@router.put("/api/app-settings")
def put_app_settings(
    body: AppSettingsUpdate,
    hub: ServerHub,
    config: ConfigFile,
    user: Annotated[UserMemory, Depends(user_memory)],
) -> dict[str, Any]:
    try:
        return service.update(body, config, user, hub)
    except service.InvalidSetting as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except service.UserMemoryUnavailable as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from None


@router.get("/api/editors", response_model=list[EditorEntry])
def get_editors() -> list[EditorEntry]:
    """The editors installed here, detected at this request: the picker's list."""
    return service.editors()


@router.get("/api/server/working")
async def working(request: Request) -> dict[str, Any]:
    """The sessions in a turn (what a stop closes forcibly) and the state folder (data, logs)."""
    stopper = request.app.state.stopper
    settings: AppSettings = request.app.state.app_settings
    return {
        "sessions": stopper.working(),
        "stopping": stopper.state,
        "state_dir": str(state_of(settings)),
    }


@router.post("/api/server/shutdown", status_code=202, response_model=None)
async def shutdown(request: Request, force: bool = False) -> dict[str, str] | JSONResponse:
    """The controlled stop; 409 with the working sessions unless ``force``."""
    stopper = getattr(request.app.state, "stopper", None)
    if stopper is None:
        raise HTTPException(status_code=501, detail="shutdown not available")
    found = stopper.working()
    if found and not force:
        return JSONResponse(
            status_code=409, content={"detail": "sessions are working", "sessions": found}
        )
    stopper.begin()
    return {"status": "stopping"}
