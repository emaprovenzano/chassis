"""HTTP request logging at ``ai_supp`` and the ``POST /api/client-log`` the UI reports to.

``server.log`` tells what the page did: every request is one line (method,
path, status, duration; the error detail for 4xx/5xx), and the UI can report its own errors.
Both are rate-limited and local only; nothing here writes anywhere but the log.
"""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import logs

http_log = logging.getLogger("chassis.http")
MAX_BODY = 4096
MAX_DETAIL = 300
MAX_MESSAGE = 500


class RequestLogMiddleware:
    """One ``http.request`` line per request, at ``ai_supp``."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        logger = logs.get("http")
        if not logger.isEnabledFor(logs.AI_SUPP):
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "?")
        path = scope.get("path", "?")
        started = time.perf_counter()
        status: int | None = None
        body = b""

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status, body
            if message["type"] == "http.response.start":
                status = message.get("status")
            elif (
                message["type"] == "http.response.body"
                and status is not None
                and status >= 400
                and len(body) < MAX_BODY
            ):
                body += message.get("body", b"")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            fields: dict[str, Any] = {
                "method": method,
                "path": path,
                "status": status,
                "duration_ms": int((time.perf_counter() - started) * 1000),
            }
            if status is not None and status >= 400:
                fields["detail"] = _detail(body)
            logs.event("http", "http.request", level=logs.AI_SUPP, **fields)


class RateLimiter:
    """At most *limit* events per *window_s* seconds (a busy UI must not flood the log)."""

    def __init__(self, limit: int = 60, window_s: float = 60.0) -> None:
        self.limit = limit
        self.window = window_s
        self._seen: deque[float] = deque()
        self._dropped = 0

    def allow(self) -> bool:
        now = time.monotonic()
        while self._seen and now - self._seen[0] > self.window:
            self._seen.popleft()
        if len(self._seen) >= self.limit:
            self._dropped += 1
            return False
        self._seen.append(now)
        return True

    def take_dropped(self) -> int:
        dropped, self._dropped = self._dropped, 0
        return dropped


def _detail(body: bytes) -> str:
    """The ``detail`` an error response carries, shortened and free of HTML."""
    if not body:
        return "-"
    text = body.decode("utf-8", errors="replace")
    try:
        payload = json.loads(text)
    except ValueError:
        return " ".join(text.split())[:MAX_DETAIL]
    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str):
            return " ".join(detail.split())[:MAX_DETAIL]
        if detail is not None:
            return json.dumps(detail, ensure_ascii=False)[:MAX_DETAIL]
    return " ".join(text.split())[:MAX_DETAIL]


def log_client_error(limiter: RateLimiter, *, path: str, status: int | None, message: str) -> bool:
    """One ``client.error`` line; ``False`` when the rate limit dropped it."""
    if not limiter.allow():
        dropped = limiter.take_dropped()
        logs.event(
            "http",
            "client.error.dropped",
            level=logs.AI_SUPP,
            count=dropped,
        )
        return False
    logs.event(
        "http",
        "client.error",
        level=logs.AI_SUPP,
        path=path[:MAX_DETAIL],
        status=status,
        message=" ".join(message.split())[:MAX_MESSAGE],
    )
    return True


class ClientLogBody(BaseModel):
    """What the UI sends when something fails on its side."""

    path: str = ""
    status: int | None = None
    message: str = ""


#: One route for the server level (onboarding, add-project) and for each project.
client_log_router = APIRouter()
_client_log_limiter = RateLimiter()


@client_log_router.post("/api/client-log", status_code=202)
def client_log(body: ClientLogBody) -> dict[str, str]:
    """A UI error reported into the server log; rate-limited, never stored."""
    log_client_error(_client_log_limiter, path=body.path, status=body.status, message=body.message)
    return {"status": "logged"}


# --- refused requests ---


def log_refusals(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def refused(request: Request, exc: StarletteHTTPException) -> Response:
        if 400 <= exc.status_code < 500 and exc.status_code not in (401, 404):
            http_log.warning(
                "%s %s -> %s: %s",
                request.method,
                request.url.path,
                exc.status_code,
                str(exc.detail)[:MAX_DETAIL],
            )
        return await http_exception_handler(request, exc)
