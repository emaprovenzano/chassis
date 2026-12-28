"""REST endpoints for channels, drafts and the stored gate output."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..core import logs
from .projects import ProjectChannelService
from .schemas import (
    ChannelInfo,
    ChannelMessage,
    DraftConfirmed,
    DraftInfo,
    MessageState,
    SessionTarget,
)
from .service import ChannelConflict, ChannelError, ChannelNotFound, ChannelService

router = APIRouter()

ChannelScope = Literal["project", "projects"]


def channel_service(request: Request, scope: ChannelScope = "project") -> ChannelService:
    request.state.channel_scope = scope
    if scope == "projects":
        service = getattr(request.app.state, "project_channels", None)
        if service is None:
            raise HTTPException(
                status_code=404, detail="channels to other projects are not available"
            )
        return cast(ChannelService, service)
    return cast(ChannelService, request.app.state.channels)


Channels = Annotated[ChannelService, Depends(channel_service)]


class EditMessageBody(BaseModel):
    text: str


class ConfirmDraftBody(BaseModel):
    target: dict[str, Any] | None = None
    text: str | None = None


class CloseChannelBody(BaseModel):
    reason: str | None = None


def http_error(exc: ChannelError) -> HTTPException:
    if isinstance(exc, ChannelNotFound):
        status = 404
    elif isinstance(exc, ChannelConflict):
        status = 409
    else:
        status = 400
    if not exc.code:
        return HTTPException(status_code=status, detail=str(exc))
    # The card gets a short recap in its own language; the whole text stays here.
    logs.event(
        "channels",
        "channel.error",
        level=logging.INFO,
        status=status,
        code=exc.code,
        detail=str(exc)[:4000],
    )
    return HTTPException(
        status_code=status,
        detail={"code": exc.code, "params": exc.params, "message": str(exc)},
    )


@contextmanager
def channel_errors() -> Iterator[None]:
    """Turn the service's errors into the HTTP answers the UI expects."""
    try:
        yield
    except ChannelError as exc:
        raise http_error(exc) from None


@router.get("/api/channels", response_model=list[ChannelInfo])
def list_channels(
    channels: Channels, request: Request, session: str | None = Query(None)
) -> list[dict[str, Any]]:
    if getattr(request.state, "channel_scope", "project") == "projects":
        service = cast(ProjectChannelService, channels)
        project_id = getattr(request.app.state, "project_id", None)
        return service.channels_in_project(project_id, session)
    return channels.channels(session)


@router.get("/api/channels/targets", response_model=list[SessionTarget])
def list_targets(channels: Channels, session: str | None = Query(None)) -> list[dict[str, Any]]:
    return channels.targets(session)


@router.get("/api/channels/{channel_id}/messages", response_model=list[ChannelMessage])
def list_messages(channel_id: str, channels: Channels, request: Request) -> list[dict[str, Any]]:
    with channel_errors():
        if getattr(request.state, "channel_scope", "project") == "projects":
            service = cast(ProjectChannelService, channels)
            project_id = getattr(request.app.state, "project_id", None)
            return service.messages_in_project(project_id, channel_id)
        return channels.messages(channel_id)


@router.get("/api/channels/drafts/{draft_id}", response_model=DraftInfo)
def get_draft(draft_id: str, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return channels.get_draft(draft_id)


@router.post("/api/channels/drafts/{draft_id}/confirm", response_model=DraftConfirmed)
async def confirm_draft(
    draft_id: str, body: ConfirmDraftBody, channels: Channels
) -> dict[str, Any]:
    with channel_errors():
        return await channels.confirm_draft(draft_id, target=body.target, text=body.text)


@router.delete("/api/channels/drafts/{draft_id}", response_model=MessageState)
def cancel_draft(draft_id: str, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return channels.cancel_draft(draft_id)


@router.post("/api/channels/{channel_id}/pause", response_model=ChannelInfo)
async def pause(channel_id: str, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return await channels.pause(channel_id)


@router.post("/api/channels/{channel_id}/resume", response_model=ChannelInfo)
async def resume(channel_id: str, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return await channels.resume(channel_id)


@router.post("/api/channels/{channel_id}/close", response_model=ChannelInfo)
async def close(
    channel_id: str, channels: Channels, body: CloseChannelBody | None = None
) -> dict[str, Any]:
    with channel_errors():
        return await channels.close(channel_id, (body or CloseChannelBody()).reason)


@router.post("/api/channels/messages/{message_id}/send-now", response_model=MessageState)
async def send_now(message_id: int, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return await channels.send_now(message_id)


@router.post("/api/channels/messages/{message_id}/edit", response_model=MessageState)
def edit(message_id: int, body: EditMessageBody, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return channels.edit(message_id, body.text)


@router.post("/api/channels/messages/{message_id}/drop", response_model=MessageState)
def drop(message_id: int, channels: Channels) -> dict[str, Any]:
    with channel_errors():
        return channels.drop(message_id)


@router.get("/api/gates/{session_id}/{number}/{repo}")
def gate_output(session_id: str, number: int, repo: str, request: Request) -> PlainTextResponse:
    gates = getattr(request.app.state, "gates", None)
    text = gates.output(session_id, number, repo) if gates is not None else None
    if text is None:
        raise HTTPException(status_code=404, detail="no output for this gate")
    return PlainTextResponse(text)
