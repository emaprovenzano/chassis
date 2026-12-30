"""The chassis tools over MCP streamable HTTP, loopback only, one bearer token per session.

The mount is fail-closed: :class:`McpHttpApp` authenticates every request itself, and a missing
token, an unknown one, a revoked one, the UI token or another project's token all get a 401 before
any tool runs. ``SecurityMiddleware`` only skips *its own* token check for a normalized ``/mcp/…``
path; Host and Origin are still checked there, and every other path is unchanged, so the two token
worlds never mix.

Two static MCP servers (reasoning: memory + todo + channels; worker: memory + todo read) expose
fixed tool lists; the session context of a call comes from a context variable set by the
authenticator, so one session's token can never act for another.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import secrets
from collections.abc import AsyncIterator
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, InputRequiredResult
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from .core import logs
from .core.security import is_mcp_path
from .tools.registry import (
    CHANNEL_TOOLS,
    CHECKPOINT_TOOLS,
    CLOSE_TOOLS,
    HTTP_SERVER_NAME,
    MEM_TOOLS,
    PROJECT_TOOLS,
    QUESTION_TOOLS,
    REASONING,
    REPORT_TOOLS,
    TITLE_TOOLS,
    WORKER,
    WORKER_TOOLS,
    ToolContext,
    invoke,
)
from .tools.server import build_server

#: The context of the call in flight; set only after the bearer token authenticated a session.
CURRENT: contextvars.ContextVar[ToolContext | None] = contextvars.ContextVar(
    "chassis_mcp_context", default=None
)
#: The shell CLI of a session posts here (``<mcp url>cli``): same token, same tools.
CLI_PATH = "/cli"
MAX_CLI_BODY = 1_000_000
NO_SESSION = ("error", "no session context")


def current_context() -> ToolContext:
    ctx = CURRENT.get()
    if ctx is None:  # pragma: no cover - the authenticator always sets it
        raise RuntimeError("no session context")
    return ctx


class McpTokenStore:
    """Session tokens: kept as hashes only, revoked by session, gone with the process."""

    def __init__(self) -> None:
        self._by_hash: dict[str, str] = {}

    def _hash(self, token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def issue(self, session_id: str) -> str:
        """One random token for *session_id*; any previous one is revoked."""
        self.revoke(session_id)
        token = secrets.token_urlsafe(32)
        self._by_hash[self._hash(token)] = session_id
        logs.register_secret(token)
        logs.event("mcp", "token.issue", level=logs.AI_SUPP, session=session_id)
        return token

    def resolve(self, token: str | None) -> str | None:
        if not token:
            return None
        return self._by_hash.get(self._hash(token))

    def revoke(self, session_id: str) -> None:
        for digest, owner in list(self._by_hash.items()):
            if owner == session_id:
                del self._by_hash[digest]
                logs.event("mcp", "token.revoke", level=logs.AI_SUPP, session=session_id)

    def revoke_all(self) -> None:
        self._by_hash.clear()

    def __len__(self) -> int:
        return len(self._by_hash)


def bearer(scope: Scope) -> str | None:
    headers = scope.get("headers") or []
    for name, value in headers:
        if name.lower() == b"authorization":
            text = value.decode("latin-1")
            prefix = "bearer "
            if text.lower().startswith(prefix):
                return text[len(prefix) :].strip() or None
    return None


async def refuse(scope: Scope, receive: Receive, send: Send) -> None:
    """The one answer to a missing, unknown or revoked token.

    The body is read first (up to ``MAX_CLI_BODY``) and dropped: closing the connection on unread
    data resets it, and the client would then see a dead server instead of the 401.
    """
    if scope["type"] == "http":
        size = 0
        while size <= MAX_CLI_BODY:
            message = await receive()
            size += len(message.get("body", b""))
            if not message.get("more_body", False):
                break
    response = JSONResponse(
        {"detail": "missing or invalid session token"},
        status_code=401,
        headers={"www-authenticate": "Bearer"},
    )
    await response(scope, receive, send)


class McpHttpApp:
    """The ASGI app mounted at ``/mcp``: authenticate, then hand over to the session's server."""

    def __init__(
        self,
        tokens: McpTokenStore,
        *,
        host: str = "127.0.0.1",
        project_channels: bool = False,
    ) -> None:
        self.tokens = tokens
        self._contexts: dict[str, ToolContext] = {}
        self._apps: dict[str, Starlette] = {}
        self._servers: dict[str, MCPServer] = {}
        self._host = host
        self._project_channels = project_channels
        #: Sessions whose agent listed the chassis tools.
        self._listed: set[str] = set()

    # -- sessions -------------------------------------------------------

    def register(self, ctx: ToolContext) -> str:
        """Remember a session's context and issue its token."""
        session_id = ctx.session_id or ""
        if not session_id:
            raise ValueError("an MCP session needs a session id")
        self._contexts[session_id] = ctx
        self._listed.discard(session_id)
        return self.tokens.issue(session_id)

    def forget(self, session_id: str) -> None:
        self._contexts.pop(session_id, None)
        self._listed.discard(session_id)
        self.tokens.revoke(session_id)

    def context(self, session_id: str) -> ToolContext | None:
        return self._contexts.get(session_id)

    def has_listed(self, session_id: str) -> bool:
        """Whether the agent of this session ever listed the chassis tools."""
        return session_id in self._listed

    def mark_listed(self, session_id: str) -> None:
        self._listed.add(session_id)

    def _on_list(self) -> None:
        ctx = CURRENT.get()
        if ctx is not None and ctx.session_id:
            self.mark_listed(ctx.session_id)

    # -- the two static servers ----------------------------------------

    def _server(self, kind: str) -> MCPServer:
        if kind not in self._servers:
            reasoning_tools = (
                set(MEM_TOOLS)
                | set(CHANNEL_TOOLS)
                | set(QUESTION_TOOLS)
                | set(CLOSE_TOOLS)
                | set(TITLE_TOOLS)
            )
            if self._project_channels:
                reasoning_tools |= set(PROJECT_TOOLS)
            allowed = (
                reasoning_tools
                if kind == REASONING
                else set(WORKER_TOOLS)
                | set(CHANNEL_TOOLS)
                | set(QUESTION_TOOLS)
                | set(CHECKPOINT_TOOLS)
                | set(REPORT_TOOLS)
            )
            self._servers[kind] = build_server(
                current_context, name=HTTP_SERVER_NAME, allowed=allowed, on_list=self._on_list
            )
        return self._servers[kind]

    def app(self, kind: str) -> Starlette:
        """The streamable HTTP app of one kind (built once, its lifespan started by the host)."""
        key = kind if kind in (REASONING, WORKER) else WORKER
        if key not in self._apps:
            # The app is mounted at /mcp, so its own route is the mount root.
            self._apps[key] = self._server(key).streamable_http_app(
                streamable_http_path="/",
                stateless_http=True,
                host=self._host,
            )
        return self._apps[key]

    @contextlib.asynccontextmanager
    async def lifespan(self, _app: Any = None) -> AsyncIterator[None]:
        """Start the streamable session managers of both apps (they need their task group)."""
        async with contextlib.AsyncExitStack() as stack:
            for kind in (REASONING, WORKER):
                app = self.app(kind)
                await stack.enter_async_context(app.router.lifespan_context(app))
            yield

    # -- ASGI -----------------------------------------------------------

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") not in {"http", "websocket"}:
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        token = bearer(scope)
        session_id = self.tokens.resolve(token)
        ctx = self._contexts.get(session_id) if session_id else None
        if ctx is None:
            await refuse(scope, receive, send)
            return
        if str(scope.get("path", "")).rstrip("/").endswith(CLI_PATH):
            await (await self._cli(ctx, Request(scope, receive)))(scope, receive, send)
            return
        var = CURRENT.set(ctx)
        try:
            await self.app(ctx.kind or WORKER)(scope, receive, send)
        finally:
            CURRENT.reset(var)

    async def _cli(self, ctx: ToolContext, request: Request) -> JSONResponse:
        """One tool call of the shell CLI: ``{"tool", "arguments"}`` in, the tool's payload out."""
        if request.method != "POST":
            return JSONResponse({"detail": "POST only"}, status_code=405)
        try:
            raw = await request.body()
            body = json.loads(raw) if raw and len(raw) <= MAX_CLI_BODY else None
        except ValueError:
            body = None
        tool = body.get("tool") if isinstance(body, dict) else None
        arguments = body.get("arguments") if isinstance(body, dict) else None
        if not isinstance(tool, str) or not isinstance(arguments, dict):
            return JSONResponse({"detail": "expected {tool, arguments}"}, status_code=400)
        outcome = invoke(ctx, tool, arguments)
        logs.event(
            "mcp",
            "cli.call",
            session=ctx.session_id,
            tool=tool,
            is_error="yes" if outcome.is_error else "no",
        )
        return JSONResponse({"payload": outcome.payload, "is_error": outcome.is_error})

    async def call_tool(
        self, session_id: str, name: str, arguments: dict[str, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        """In-process call for tests and tools: same context, no HTTP."""
        ctx = self._contexts.get(session_id)
        if ctx is None:
            raise LookupError(NO_SESSION[1])
        var = CURRENT.set(ctx)
        try:
            return await self._server(ctx.kind or WORKER).call_tool(name, arguments or {})
        finally:
            CURRENT.reset(var)


def mount_mcp(app: Any, tokens: McpTokenStore, *, project_channels: bool = False) -> McpHttpApp:
    """Mount the endpoint at ``/mcp`` and keep its lifespan alive with the host app."""
    mcp = McpHttpApp(tokens, project_channels=project_channels)
    app.mount("/mcp", mcp)
    previous = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(host: Any) -> AsyncIterator[None]:
        async with mcp.lifespan(), previous(host) as state:
            yield state

    app.router.lifespan_context = lifespan
    return mcp


__all__ = [
    "CURRENT",
    "McpHttpApp",
    "McpTokenStore",
    "bearer",
    "current_context",
    "is_mcp_path",
    "mount_mcp",
    "refuse",
]
