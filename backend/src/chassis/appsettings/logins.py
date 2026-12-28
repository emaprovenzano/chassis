"""The signed-in windows and browsers: list them, end one, or end all the others."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..core import logs
from ..core.auth import SessionStore
from .schemas import LoginInfo, LoginList, RevokedCount

router = APIRouter()


def login_sessions(request: Request) -> SessionStore:
    return cast(SessionStore, request.app.state.login_sessions)


Sessions = Annotated[SessionStore, Depends(login_sessions)]


def _current(request: Request) -> str | None:
    """The cookie secret the middleware authenticated this request with, when it was a cookie."""
    secret = request.scope.get("state", {}).get("login_secret")
    return secret if isinstance(secret, str) else None


def _iso(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, UTC).isoformat()


@router.get("/api/logins", response_model=LoginList)
def logins(request: Request, store: Sessions) -> LoginList:
    current = store.id_of(_current(request))
    return LoginList(
        sessions=[
            LoginInfo(
                id=row.id,
                kind=row.kind,
                label=row.label,
                created=_iso(row.created),
                last_seen=_iso(row.last_seen),
                current=row.id == current,
            )
            for row in store.list()
        ]
    )


@router.delete("/api/logins/{login_id}", status_code=204)
def end_login(login_id: str, store: Sessions) -> Response:
    if not store.revoke_id(login_id):
        raise HTTPException(status_code=404, detail={"code": "LOGIN_NOT_FOUND"})
    logs.event("auth", "login.revoked", count=1)
    return Response(status_code=204)


@router.post("/api/logins/revoke-others", response_model=RevokedCount)
def end_other_logins(request: Request, store: Sessions) -> RevokedCount:
    secret = _current(request)
    if secret is None:
        raise HTTPException(status_code=409, detail={"code": "NO_CURRENT_LOGIN"})
    ended = store.revoke_others(secret)
    logs.event("auth", "login.revoked", count=ended)
    return RevokedCount(ended=ended)
