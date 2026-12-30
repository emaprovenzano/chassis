"""REST and WebSocket endpoints exposing the run registry."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Iterator
from typing import Annotated, Any, Literal, TypeVar, cast

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..core.wsutil import watch_client
from ..sessions.errors import (
    EngineStartError,
    ExternalSessionLive,
    ExternalSessionStillRunning,
    InvalidRequest,
    SessionError,
    SessionNotFound,
)
from ..sessions.manager import SessionManager
from . import service
from .registry import RunRegistry
from .schemas import ChassisEvent, RunSummary

DEFAULT_EVENT_LIMIT = 500

router = APIRouter()
T = TypeVar("T")


def run_registry(conn: HTTPConnection) -> RunRegistry:
    return cast(RunRegistry, conn.app.state.run_registry)


def session_manager(conn: HTTPConnection) -> SessionManager | None:
    return getattr(conn.app.state, "session_manager", None)


Registry = Annotated[RunRegistry, Depends(run_registry)]
Manager = Annotated[SessionManager | None, Depends(session_manager)]


class ResumeRequest(BaseModel):
    kind: Literal["reasoning", "worker"] | None = None
    takeover: bool = False


def or_404[T](fn: Callable[..., T], *args: Any) -> T:
    try:
        return fn(*args)
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="run not found") from None


@contextlib.contextmanager
def run_errors() -> Iterator[None]:
    """Unknown run is 404, a state that forbids the action is 409."""
    try:
        yield
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="run not found") from None
    except service.RunConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/api/runs/{run_id}/stop", response_model=RunSummary)
async def stop_run(run_id: str, registry: Registry, manager: Manager) -> RunSummary:
    with run_errors():
        return await service.stop_run(registry, manager, run_id)


@router.post("/api/runs/{run_id}/mark-done", response_model=RunSummary)
async def mark_run_done(run_id: str, registry: Registry, manager: Manager) -> RunSummary:
    with run_errors():
        return await service.mark_done(registry, manager, run_id)


def _live_run_refusal(exc: ExternalSessionLive | ExternalSessionStillRunning) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": str(exc), "pid": exc.pid, "kind": exc.kind}
    )


@router.post("/api/runs/{run_id}/resume", response_model=RunSummary)
async def resume_run(
    run_id: str, manager: Manager, body: ResumeRequest | None = None
) -> RunSummary | JSONResponse:
    if manager is None:
        raise HTTPException(status_code=404, detail="run not found")
    body = body or ResumeRequest()
    try:
        return await manager.resume_external(run_id, body.kind, body.takeover)
    except (ExternalSessionLive, ExternalSessionStillRunning) as exc:
        return _live_run_refusal(exc)
    except (SessionNotFound, ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="run not found") from None
    except EngineStartError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    except (InvalidRequest, SessionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def _live_summary(manager: SessionManager | None, summary: RunSummary) -> RunSummary:
    session = manager.maybe_get(summary.run_id) if manager is not None else None
    return session.with_auto_review(summary) if session is not None else summary


@router.get("/api/runs", response_model=list[RunSummary])
def list_runs(registry: Registry, manager: Manager) -> list[RunSummary]:
    return [_live_summary(manager, summary) for summary in registry.list()]


@router.get("/api/runs/{run_id}", response_model=RunSummary)
def get_run(run_id: str, registry: Registry, manager: Manager) -> RunSummary:
    return _live_summary(manager, or_404(registry.summary, run_id))


@router.get("/api/runs/{run_id}/events", response_model=list[ChassisEvent])
def get_events(
    run_id: str, registry: Registry, after: int = -1, limit: int = DEFAULT_EVENT_LIMIT
) -> list[ChassisEvent]:
    return or_404(registry.events, run_id, after, limit)


@router.websocket("/ws/runs/{run_id}")
async def follow_run(websocket: WebSocket, run_id: str, registry: Registry) -> None:
    try:
        following = await service.open_following(registry, run_id)
    except (ValueError, FileNotFoundError):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    disconnected = asyncio.Event()
    watcher = asyncio.create_task(watch_client(websocket, disconnected))
    try:
        await websocket.send_json(following.first_message())
        async for message in service.follow(registry, run_id, following, disconnected):
            await websocket.send_json(message)
    except (WebSocketDisconnect, RuntimeError, ValueError, FileNotFoundError):
        pass
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
