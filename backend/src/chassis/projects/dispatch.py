"""ASGI layer that hands ``/api/p/<id>/...`` to the app of that project."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .. import mcp_http
from ..core.discovery import DiscoveryError
from .errors import ProjectNotFound
from .hub import Hub, ProjectUnavailable

PROJECT_ROUTE = re.compile(r"^/(api|ws|mcp)/p/([A-Za-z0-9._-]+)(/.*)?$")


class ProjectDispatch:
    """ASGI layer: ``/api/p/<id>/x`` runs ``/api/x`` in the app of project ``<id>``."""

    def __init__(self, app: ASGIApp, *, hub: Hub) -> None:
        self.app = app
        self.hub = hub

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        match = PROJECT_ROUTE.match(scope["path"])
        if match is None:
            await self.app(scope, receive, send)
            return
        kind, ident, rest = match.group(1), match.group(2), match.group(3) or "/"
        if kind == "mcp" and not self.hub.knows_token(ident, mcp_http.bearer(scope)):
            # Before the project is looked up or built: nobody without a session's token learns
            # which projects exist, or starts one.
            await mcp_http.refuse(scope, receive, send)
            return
        try:
            runtime = await asyncio.to_thread(self.hub.runtime, ident)
        except ProjectNotFound:
            await self._refuse(scope, send, 404, "unknown project")
            return
        except ProjectUnavailable:
            await self._refuse(scope, send, 409, "project unavailable")
            return
        except DiscoveryError as exc:
            await self._refuse(
                scope,
                send,
                409,
                str(exc),
                code=exc.code or None,
                params=exc.params,
            )
            return
        # The project app is called directly, so its lifespan has to be entered here.
        await self.hub.ensure_started(runtime)
        path = f"/{kind}{rest}"
        inner = {**scope, "path": path, "raw_path": path.encode("latin-1")}
        await runtime.app(inner, receive, send)

    @staticmethod
    async def _refuse(
        scope: Scope,
        send: Send,
        status: int,
        detail: str,
        *,
        code: str | None = None,
        params: dict[str, str] | None = None,
    ) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008, "reason": detail})
            return
        body: dict[str, Any] = {"detail": detail}
        if code:
            body["code"] = code
            body["params"] = params or {}
        response = JSONResponse(body, status_code=status)
        await response(scope, _empty_receive, send)


async def _empty_receive() -> dict[str, Any]:
    return {"type": "http.request", "body": b"", "more_body": False}
