"""REST and WebSocket endpoints for interactive sessions."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Iterator
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse

from ..attachments.service import AttachmentNotFound
from ..core import logs
from ..core.wsutil import watch_client
from ..runs.schemas import RunSummary
from . import service
from .errors import (
    ApprovalNotFound,
    EngineStartError,
    ExternalSessionLive,
    ExternalSessionStillRunning,
    FirstTurnFailed,
    SessionClosed,
    SessionError,
    SessionNotFound,
    SessionPinned,
    TurnInProgress,
)
from .manager import SessionManager
from .schemas import (
    ApprovalDecisionRequest,
    ApprovalInfo,
    ApprovalResolved,
    CreateSessionRequest,
    EffortReply,
    EffortRequest,
    HistoryPage,
    PermissionModeReply,
    PermissionModeRequest,
    PinRequest,
    PurgeRequest,
    RenameSessionRequest,
    ReopenRequest,
    SendMessageRequest,
    SessionStatusReply,
    StatusReply,
)

HISTORY_PAGE_MESSAGES = 20
HISTORY_MAX_MESSAGES = 100
#: The technical text kept in server.log for an error the person sees as a short recap.
MAX_LOGGED_ERROR_CHARS = 4000

router = APIRouter()


def session_manager(conn: HTTPConnection) -> SessionManager:
    return cast(SessionManager, conn.app.state.session_manager)


Manager = Annotated[SessionManager, Depends(session_manager)]


def http_error(exc: SessionError) -> HTTPException:
    if isinstance(exc, (SessionNotFound, ApprovalNotFound)):
        status = 404
    elif isinstance(exc, (TurnInProgress, SessionClosed, SessionPinned)):
        status = 409
    elif isinstance(exc, (EngineStartError, FirstTurnFailed)):
        status = 502
    else:
        status = 400
    if not exc.code:
        return HTTPException(status_code=status, detail=str(exc))
    # The person gets a short recap in its own language; the whole text stays here.
    logs.event(
        "sessions",
        "session.error",
        level=logging.INFO,
        status=status,
        code=exc.code,
        detail=str(exc)[:MAX_LOGGED_ERROR_CHARS],
    )
    return HTTPException(
        status_code=status,
        detail={"code": exc.code, "params": exc.params, "message": str(exc)},
    )


@contextlib.contextmanager
def session_errors() -> Iterator[None]:
    """Turn the manager's errors into the HTTP answers the UI expects."""
    try:
        yield
    except SessionError as exc:
        raise http_error(exc) from None
    except AttachmentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.post("/api/sessions", response_model=RunSummary)
async def create_session(body: CreateSessionRequest, manager: Manager) -> RunSummary:
    with session_errors():
        return await service.create(manager, body)


@router.patch("/api/sessions/{session_id}", response_model=RunSummary)
async def rename_session(
    session_id: str, body: RenameSessionRequest, manager: Manager
) -> RunSummary:
    with session_errors():
        return await manager.rename(session_id, body.title)


@router.post("/api/sessions/{session_id}/fork", response_model=RunSummary)
async def fork_session(session_id: str, manager: Manager) -> RunSummary:
    with session_errors():
        return await manager.fork(session_id)


@router.post("/api/sessions/{session_id}/reopen", response_model=RunSummary)
async def reopen_session(
    session_id: str, manager: Manager, body: ReopenRequest | None = None
) -> RunSummary | JSONResponse:
    body = body or ReopenRequest()
    try:
        return await manager.reopen(session_id, body.takeover)
    except (ExternalSessionLive, ExternalSessionStillRunning) as exc:
        return JSONResponse(
            status_code=409, content={"detail": str(exc), "pid": exc.pid, "kind": exc.kind}
        )
    except SessionError as exc:
        raise http_error(exc) from None


@router.get("/api/sessions/{session_id}/history", response_model=HistoryPage)
async def session_history(
    session_id: str,
    manager: Manager,
    before: str | None = None,
    messages: int = Query(HISTORY_PAGE_MESSAGES, ge=1, le=HISTORY_MAX_MESSAGES),
) -> HistoryPage:
    try:
        with session_errors():
            return await service.history(manager, session_id, before, messages)
    except service.InvalidCursor:
        raise HTTPException(status_code=400, detail="invalid cursor") from None


@router.post("/api/sessions/{session_id}/messages", status_code=202, response_model=StatusReply)
async def send_message(
    session_id: str, body: SendMessageRequest, manager: Manager
) -> dict[str, str]:
    with session_errors():
        await manager.send(session_id, body.text, body.attachments)
    return {"status": "accepted"}


@router.post("/api/sessions/{session_id}/interrupt", status_code=202, response_model=StatusReply)
async def interrupt(session_id: str, manager: Manager) -> dict[str, str]:
    with session_errors():
        await manager.interrupt(session_id)
    return {"status": "accepted"}


@router.post("/api/sessions/{session_id}/permission-mode", response_model=PermissionModeReply)
async def set_permission_mode(
    session_id: str, body: PermissionModeRequest, manager: Manager
) -> dict[str, str]:
    with session_errors():
        await manager.set_permission_mode(session_id, body.mode)
    return {"mode": body.mode}


@router.post("/api/sessions/{session_id}/effort", response_model=EffortReply)
async def set_effort(session_id: str, body: EffortRequest, manager: Manager) -> dict[str, str]:
    with session_errors():
        await manager.set_effort(session_id, body.effort)
    return {"effort": body.effort}


@router.get("/api/sessions/{session_id}/approvals", response_model=list[ApprovalInfo])
async def pending_approvals(session_id: str, manager: Manager) -> list[ApprovalInfo]:
    with session_errors():
        return manager.get(session_id).pending_approvals()


@router.post("/api/sessions/{session_id}/approvals/{approval_id}", response_model=ApprovalResolved)
async def resolve_approval(
    session_id: str, approval_id: str, body: ApprovalDecisionRequest, manager: Manager
) -> dict[str, str]:
    with session_errors():
        await manager.resolve_approval(session_id, approval_id, body.decision, body.message)
    return {"approval_id": approval_id, "decision": body.decision}


@router.post("/api/sessions/{session_id}/close", response_model=SessionStatusReply)
async def close_session(session_id: str, manager: Manager) -> dict[str, str]:
    with session_errors():
        await manager.close(session_id)
    return {"status": "closed", "session_id": session_id}


@router.delete("/api/sessions/{session_id}", response_model=SessionStatusReply)
async def delete_session(session_id: str, manager: Manager) -> dict[str, str]:
    """Delete a session into the trash (external ones are hidden); memory is untouched."""
    with session_errors():
        outcome = await manager.delete(session_id)
    return {"status": outcome, "session_id": session_id}


@router.post("/api/sessions/{session_id}/archive", response_model=RunSummary)
async def archive_session(session_id: str, manager: Manager) -> RunSummary:
    with session_errors():
        return await manager.archive(session_id)


@router.post("/api/sessions/{session_id}/pin", response_model=RunSummary)
async def pin_session(session_id: str, body: PinRequest, manager: Manager) -> RunSummary:
    with session_errors():
        return await manager.set_pinned(session_id, body.pinned)


@router.get("/api/trash")
async def list_trash(manager: Manager) -> list[dict[str, Any]]:
    return await manager.trash()


@router.post("/api/trash/{session_id}/restore")
async def restore_trashed(session_id: str, manager: Manager) -> dict[str, str]:
    with session_errors():
        await manager.restore(session_id)
    return {"status": "restored", "session_id": session_id}


@router.post("/api/trash/purge")
async def purge_trash(body: PurgeRequest, manager: Manager) -> dict[str, int]:
    try:
        return {"deleted": await manager.purge_trash(body.run_ids)}
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid run id") from None


@router.delete("/api/trash")
async def empty_trash(manager: Manager) -> dict[str, int]:
    return {"deleted": await manager.empty_trash()}


@router.websocket("/ws/sessions/{session_id}")
async def follow_session(websocket: WebSocket, session_id: str, manager: Manager) -> None:
    try:
        session = manager.get(session_id)
    except SessionNotFound:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    queue = session.subscribe()
    disconnected = asyncio.Event()
    watcher = asyncio.create_task(watch_client(websocket, disconnected))
    try:
        async for message in service.feed(manager, session_id, queue, disconnected):
            await websocket.send_json(message)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        session.unsubscribe(queue)
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
