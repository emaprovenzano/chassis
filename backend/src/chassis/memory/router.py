"""Memory API: files, git history, the staging queue and the todo board."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import history as history_mod
from . import service
from . import specs as specs_mod
from .service import MemoryStack, Rejected
from .staging import MAX_LIMIT

router = APIRouter()
#: Review errors that are not a plain 400: the note is gone, or is not waiting any more.
REVIEW_STATUS = {"not_found": 404, "not_pending": 409, "conflict": 409}


def memory_stack(request: Request) -> MemoryStack:
    return cast(MemoryStack, request.app.state.memory)


Stack = Annotated[MemoryStack, Depends(memory_stack)]


class StagingNote(BaseModel):
    text: str
    kind: Literal["remember", "update", "forget"] = "remember"
    target: str | None = None


class NoteEdit(BaseModel):
    """Apply a note, optionally with its text or target changed first."""

    text: str | None = None
    target: str | None = None


class NoteReject(BaseModel):
    reason: str | None = None


class SessionNotes(BaseModel):
    session_id: str


class TodoSession(BaseModel):
    run_id: str


@router.get("/api/memory")
def listing(stack: Stack) -> dict[str, Any]:
    return service.listing(stack)


class SpecEntry(BaseModel):
    """A row of the project's ``specs/INDEX.md``."""

    id: str
    title: str
    status: str
    file: str


@router.get("/api/memory/specs")
def specs(stack: Stack) -> list[SpecEntry]:
    """The project's specs (id, title, status, file) as its ``specs/INDEX.md`` lists them."""
    return [SpecEntry(**vars(row)) for row in specs_mod.list_specs(stack.meta_dir)]


@router.get("/api/memory/external")
def external(stack: Stack) -> dict[str, Any]:
    return service.external_view(stack.store)


@router.get("/api/memory/file")
def file(path: str, stack: Stack) -> dict[str, Any]:
    try:
        return service.file_view(stack, path)
    except service.NotFound:
        raise HTTPException(status_code=404, detail="not found") from None
    except service.NotAFile:
        raise HTTPException(status_code=400, detail="not a file") from None


@router.get("/api/memory/history")
def history(stack: Stack, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return service.history(stack, limit)


@router.post("/api/memory/history/{sha}/undo", status_code=201, response_model=None)
def history_undo(sha: str, stack: Stack) -> Any:
    try:
        return service.undo(stack, sha)
    except history_mod.UndoError as exc:
        if exc.status == 400:
            raise HTTPException(status_code=400, detail=exc.detail) from exc
        return JSONResponse(
            status_code=exc.status, content={"code": exc.code, "detail": exc.detail}
        )


@router.get("/api/memory/staging")
def staging_list(
    stack: Stack,
    status: str | None = None,
    limit: int = Query(50, ge=1, le=MAX_LIMIT),
    before_id: int | None = None,
) -> list[dict[str, Any]]:
    try:
        return service.staging_list(stack, status, limit, before_id)
    except Rejected as exc:
        raise HTTPException(status_code=400, detail=exc.code) from exc


@router.post("/api/memory/staging")
def staging_add(note: StagingNote, stack: Stack) -> dict[str, Any]:
    try:
        note_id = service.staging_add(stack, note.text, note.kind, note.target)
    except Rejected as exc:
        raise HTTPException(status_code=400, detail=exc.code) from exc
    return {"id": note_id}


def _review_error(exc: Rejected) -> HTTPException:
    status = REVIEW_STATUS.get(exc.code, 400)
    return HTTPException(status_code=status, detail=exc.code)


@router.post("/api/memory/staging/apply-session")
def staging_apply_session(body: SessionNotes, stack: Stack) -> dict[str, Any]:
    return service.review_session(stack, body.session_id)


@router.post("/api/memory/staging/{note_id}/apply")
def staging_apply(note_id: int, stack: Stack, body: NoteEdit | None = None) -> dict[str, Any]:
    edit = body or NoteEdit()
    try:
        return service.review_apply(stack, note_id, edit.text, edit.target)
    except Rejected as exc:
        raise _review_error(exc) from exc


@router.post("/api/memory/staging/{note_id}/reject")
def staging_reject(note_id: int, stack: Stack, body: NoteReject | None = None) -> dict[str, Any]:
    try:
        return service.review_reject(stack, note_id, body.reason if body else None)
    except Rejected as exc:
        raise _review_error(exc) from exc


@router.get("/api/todos")
def todos(stack: Stack, done_limit: int = Query(10, ge=0, le=service.ALL)) -> dict[str, Any]:
    try:
        return service.todos(stack, done_limit)
    except service.TodoUnreadable as exc:
        raise HTTPException(status_code=500, detail="todo_unreadable") from exc


@router.post("/api/todos/{item_id}/sessions")
def add_todo_session(item_id: str, body: TodoSession, stack: Stack) -> dict[str, Any]:
    try:
        return service.add_todo_session(stack, item_id, body.run_id)
    except Rejected as exc:
        raise HTTPException(
            status_code=service.TODO_STATUS_CODES.get(exc.code, 400), detail=exc.code
        ) from exc
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(status_code=500, detail="io_error") from exc
