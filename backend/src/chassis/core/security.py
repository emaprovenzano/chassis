"""Localhost security: Host/Origin checks, one-time login codes, browser sessions."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import posixpath
import secrets
import time
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlencode

from starlette.datastructures import Headers, QueryParams
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import logs
from .auth import SESSION_TTL_S, CodeStore, SessionStore, device_of, identity_proof
from .userdirs import UI_HOST

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
TOKEN_HEADER = "x-chassis-token"
TOKEN_COOKIE = "chassis_token"
#: How often a run of refused codes reaches the log: WARNING once a minute, never the code.
REFUSED_CODE_LOG_S = 60
#: Where the server proves to the CLI that it is the one of ``server.json``.
IDENTITY_PATH = "/api/server/identity"
#: How often an open stream checks that its login still stands (another process may end it).
LOGIN_RECHECK_S = 5.0
STREAM_PATH = "/api/events"


def cookie_name(port: int) -> str:
    """One cookie per instance: cookies are shared between ports of the same host."""
    return f"{TOKEN_COOKIE}_{port}"


def is_mcp_path(path: str) -> bool:
    """Whether *path* is the MCP endpoint, after normalization (never ``..`` out of it)."""
    raw = path.replace("\\", "/")
    normalized = posixpath.normpath(raw)
    return normalized == "/mcp" or normalized.startswith("/mcp/")


LOGIN_PAGE = b"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>chassis: sign in again</title>
<style>
:root{--bg:#f7f2e1;--card:#fcf9ef;--border:#d9d0b0;--text:#3b3428;--muted:#5a5140;
--accent:#dc9a2a;--accent-fg:#84540a;--well:#ece5cd}
@media (prefers-color-scheme:dark){:root{--bg:#16171f;--card:#1d1f29;--border:#323646;
--text:#eceae4;--muted:#b9bac8;--accent:#f2b04c;--accent-fg:#f2b04c;--well:#0e0f15}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:1rem;
background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{width:100%;max-width:30rem;padding:1.5rem;background:var(--card);
border:1px solid var(--border);border-left:4px solid var(--accent);border-radius:10px}
h1{margin:0 0 .75rem;font-size:1.25rem;font-weight:600}
p{margin:0 0 .75rem;color:var(--muted)}
p:last-child{margin-bottom:0}
code{padding:.1rem .4rem;border-radius:6px;background:var(--well);color:var(--accent-fg);
font:.875em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
</style>
</head>
<body>
<main>
<h1>This window is not signed in</h1>
<p>chassis is running, but this browser has no valid login for it.</p>
<p>In a terminal, run <code>chassis open</code>. It opens chassis already signed in;
then you can reopen this app.</p>
<p lang="it">Questa finestra non ha accesso. In un terminale esegui <code>chassis open</code>:
apre chassis gi&agrave; autenticato, poi puoi riaprire questa app.</p>
</main>
</body>
</html>
"""


def is_document_navigation(scope: Scope, headers: Headers) -> bool:
    """A browser loading a page (a tab, the installed app), as opposed to the page's own calls."""
    if scope["method"] not in {"GET", "HEAD"}:
        return False
    path = scope.get("path", "")
    if path == "/api" or path.startswith("/api/") or is_mcp_path(path):
        return False
    dest = headers.get("sec-fetch-dest")
    if dest is not None:
        return dest in {"document", "iframe"}
    return "text/html" in headers.get("accept", "")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SecurityMiddleware:
    """Reject DNS-rebinding, cross-origin writes and unauthenticated requests."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        port: int,
        token_hash: str,
        sessions: SessionStore | None = None,
        codes: CodeStore | None = None,
        canonical_host: str | None = None,
        server_key: str | None = None,
    ) -> None:
        self.app = app
        self.port = port
        self.canonical_host = canonical_host
        self.token_hash = token_hash
        self.server_key = server_key
        self.sessions = sessions
        self.codes = codes
        self.cookie_name = cookie_name(port)
        names = ("127.0.0.1", "localhost", UI_HOST)
        self.allowed_hosts = frozenset(f"{name}:{port}" for name in names)
        self.allowed_origins = frozenset(f"http://{name}:{port}" for name in names)
        self._refused_codes = 0
        self._refused_logged_at: float | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        is_websocket = scope["type"] == "websocket"

        if headers.get("host") not in self.allowed_hosts:
            await self._reject(scope, send, 403, "invalid host")
            return

        if is_websocket or scope["method"] not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and origin not in self.allowed_origins:
                await self._reject(scope, send, 403, "invalid origin")
                return

        if self.server_key and not is_websocket and scope.get("path") == IDENTITY_PATH:
            nonce = QueryParams(scope.get("query_string", b"")).get("nonce", "")
            proof = identity_proof(self.server_key, self.port, nonce)
            await PlainTextResponse(proof)(scope, receive, send)
            return

        if await self._exchange_code(scope, headers, send):
            return

        if is_mcp_path(scope.get("path", "")):
            # The MCP endpoint authenticates its own session bearer token (fail-closed); the UI
            # token is not accepted there and the session token is not accepted anywhere else.
            await self.app(scope, receive, send)
            return

        cookie_secret = self._cookie_token(headers)
        cookie_session = bool(
            self.sessions is not None
            and cookie_secret is not None
            and self.sessions.valid(cookie_secret)
        )
        # The static token is accepted in a header only: never in a URL, never in a cookie.
        header_token = headers.get(TOKEN_HEADER)
        token_ok = header_token is not None and self._matches(header_token)
        if not (cookie_session or token_ok):
            if not is_websocket and is_document_navigation(scope, headers):
                await self._login_page(send)
                return
            await self._reject(scope, send, 401, "missing or invalid token")
            return

        if cookie_session and self.sessions is not None and cookie_secret is not None:
            self.sessions.touch(cookie_secret)
            # The routes tell the current session from this, without parsing the cookie again.
            scope.setdefault("state", {})["login_secret"] = cookie_secret
            if is_websocket or scope.get("path") == STREAM_PATH:
                await self._until_logged_out(scope, receive, send, cookie_secret)
                return

        await self.app(scope, receive, send)

    async def _until_logged_out(
        self, scope: Scope, receive: Receive, send: Send, secret: str
    ) -> None:
        """Run a stream and close it once its login has ended or expired."""
        assert self.sessions is not None
        run = asyncio.ensure_future(self.app(scope, receive, send))
        try:
            while not (await asyncio.wait({run}, timeout=LOGIN_RECHECK_S))[0]:
                if self.sessions.valid(secret):
                    continue
                run.cancel()
                await asyncio.wait({run})
                with contextlib.suppress(RuntimeError):  # it closed by itself meanwhile
                    if scope["type"] == "websocket":
                        await send({"type": "websocket.close", "code": 1008})
                    else:
                        await send({"type": "http.response.body", "body": b""})
                return
            await run
        finally:
            run.cancel()

    async def _exchange_code(self, scope: Scope, headers: Headers, send: Send) -> bool:
        """``GET ...?code=<one-time code>``: set the session cookie and redirect to a clean URL.

        A browser page load on another host than the canonical one is first sent there with the
        code untouched, so the cookie is set for the canonical host only. A caller that is not a
        page load (the CLI) gets its cookie on whatever host it used.
        """
        if self.codes is None or self.sessions is None or scope["type"] != "http":
            return False
        if scope["method"] != "GET":
            return False
        params = QueryParams(scope.get("query_string", b""))
        code = params.get("code")
        if code is None:
            return False
        path = scope["path"]
        if not path.startswith("/") or path.startswith("//") or "\\" in path:
            path = "/"  # never a redirect to another host
        if self._off_canonical(headers) and is_document_navigation(scope, headers):
            query = scope.get("query_string", b"").decode("latin-1")
            target = f"http://{self.canonical_host}:{self.port}{path}" + (
                f"?{query}" if query else ""
            )
            await self._redirect(send, target)
            return True
        if not self.codes.redeem(code):
            self._refused_codes += 1
            now = time.monotonic()
            if (
                self._refused_logged_at is None
                or now - self._refused_logged_at >= REFUSED_CODE_LOG_S
            ):
                self._refused_logged_at = now
                logs.event(
                    "auth",
                    "code.refused",
                    level=logging.WARNING,
                    count=self._refused_codes,
                )
                self._refused_codes = 0  # the next line counts the next minute, not the total
            return False
        kind, label = device_of(headers.get("user-agent", ""))
        secret = self.sessions.create(kind=kind, label=label)
        # Signing in again replaces the session this client already had: `chassis open` on an
        # open window must not leave another "chassis app" line behind for seven days.
        previous = self._cookie_token(headers)
        if previous is not None and self.sessions.valid(previous):
            self.sessions.revoke(previous)
        rest = urlencode([(k, v) for k, v in params.multi_items() if k != "code"])
        location = path + (f"?{rest}" if rest else "")
        cookie = (
            f"{self.cookie_name}={secret}; HttpOnly; SameSite=Strict; Path=/; "
            f"Max-Age={SESSION_TTL_S}"
        )
        await self._redirect(send, location, cookie)
        return True

    def _off_canonical(self, headers: Headers) -> bool:
        return (
            self.canonical_host is not None
            and headers.get("host") != f"{self.canonical_host}:{self.port}"
        )

    async def _redirect(self, send: Send, location: str, cookie: str | None = None) -> None:
        extra = [] if cookie is None else [(b"set-cookie", cookie.encode("latin-1"))]
        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [
                    (b"location", location.encode("latin-1")),
                    *extra,
                    (b"cache-control", b"no-store"),
                    (b"content-length", b"0"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b""})

    def _matches(self, candidate: str) -> bool:
        return secrets.compare_digest(hash_token(candidate), self.token_hash)

    def _cookie_token(self, headers: Headers) -> str | None:
        raw = headers.get("cookie")
        if not raw:
            return None
        jar = SimpleCookie()
        try:
            jar.load(raw)
        except CookieError:
            return None
        morsel = jar.get(self.cookie_name)
        return morsel.value if morsel is not None else None

    async def _login_page(self, send: Send) -> None:
        """401 for a page load: how to get back in, in place of the bare JSON."""
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"text/html; charset=utf-8"),
                    (b"content-length", str(len(LOGIN_PAGE)).encode("ascii")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": LOGIN_PAGE})

    async def _reject(self, scope: Scope, send: Send, status: int, detail: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008, "reason": detail})
            return
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
