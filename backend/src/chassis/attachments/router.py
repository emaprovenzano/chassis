"""Attachments API: upload, discard a draft, and fetch a draft or a sent file."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.requests import HTTPConnection
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from .schemas import AttachmentInfo
from .service import (
    AttachmentFile,
    AttachmentNotFound,
    Attachments,
    AttachmentTooLarge,
    content_disposition,
)

router = APIRouter()

#: The response header that stops browsers sniffing another type out of the bytes.
NOSNIFF = {"X-Content-Type-Options": "nosniff"}


def attachments_of(conn: HTTPConnection) -> Attachments:
    return cast(Attachments, conn.app.state.attachments)


AttachmentsDep = Annotated[Attachments, Depends(attachments_of)]


@router.post("/api/attachments", response_model=AttachmentInfo)
async def upload_attachment(
    request: Request, attachments: AttachmentsDep, name: str = ""
) -> AttachmentInfo:
    """Raw body, streamed to a temporary file and renamed when complete."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            too_big = int(declared) > attachments.max_bytes()
        except ValueError:
            too_big = False
        if too_big:
            raise HTTPException(status_code=413, detail=_too_large())
    upload = await run_in_threadpool(attachments.begin, name)
    try:
        async for chunk in request.stream():
            if chunk:
                await run_in_threadpool(upload.write, chunk)
        return await run_in_threadpool(upload.finish)
    except AttachmentTooLarge:
        upload.abort()
        raise HTTPException(status_code=413, detail=_too_large()) from None
    except BaseException:
        upload.abort()
        raise


def _too_large() -> str:
    return "file is over 2 GB"


@router.delete("/api/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: str, attachments: AttachmentsDep) -> Response:
    """Remove a draft that was not sent; an unknown id is still 204."""
    attachments.remove(attachment_id)
    return Response(status_code=204)


@router.get("/api/attachments/{attachment_id}")
def get_attachment(attachment_id: str, attachments: AttachmentsDep) -> FileResponse:
    """The stored draft file (the thumbnail of a restored draft)."""
    try:
        return _file_response(attachments.draft_file(attachment_id))
    except AttachmentNotFound:
        raise HTTPException(status_code=404, detail="attachment not found") from None


@router.get("/api/sessions/{session_id}/attachments/{attachment_id}")
def get_session_attachment(
    session_id: str, attachment_id: str, attachments: AttachmentsDep
) -> FileResponse:
    """The file of an attachment sent in a message of that session."""
    try:
        return _file_response(attachments.session_file(session_id, attachment_id))
    except AttachmentNotFound:
        raise HTTPException(status_code=404, detail="attachment not found") from None


def _file_response(file: AttachmentFile) -> FileResponse:
    headers = {
        **NOSNIFF,
        "Content-Disposition": content_disposition(file.mime, file.name),
    }
    return FileResponse(
        file.path,
        media_type=file.mime,
        headers=headers,
    )
