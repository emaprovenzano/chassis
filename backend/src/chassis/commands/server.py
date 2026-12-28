"""``start``, ``restart``, ``status`` and the foreground server."""

from __future__ import annotations

import argparse
import errno
import logging
import os
import re
import secrets
import socket
import sys
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, cast

import uvicorn
from fastapi import FastAPI
from starlette.types import ASGIApp, Receive, Scope, Send

from .. import buildui
from ..core import logs, tomlfile, userdirs
from ..core.auth import ensure_token_hash
from ..core.config import AppSettings
from ..core.discovery import (
    DiscoveryError,
    resolve_meta,
)
from ..memory.usermem import UserMemory
from ..sessions.stopping import Stopper
from ..window import (
    remove_server_file,
    write_server_file,
)
from . import common, launcher, output

if TYPE_CHECKING:
    pass


def start(args: argparse.Namespace) -> int:
    try:
        note = buildui.maybe_build(enabled=not getattr(args, "no_build", False))
    except buildui.BuildFailed as exc:
        output.emit([("error", "ui", str(exc))])
        return common.EXIT_ERROR
    if note is not None:
        output.emit([(note[0], "ui", note[1])])
    return launcher.launch(
        args.root,
        args.port,
        browser=args.browser,
        no_browser=args.no_browser,
        log_level=getattr(args, "log", None),
    )


def restart(args: argparse.Namespace) -> int:
    code = launcher.stop(force=args.force)
    if code not in (common.EXIT_OK, common.EXIT_NOT_RUNNING):
        return code
    return start(args)


def status(args: argparse.Namespace) -> int:
    from ..sessions import hygiene

    entries = launcher.registry().list()
    facts = launcher.server_facts()
    rows = hygiene.collect(common.project_registries(None, every=True))
    found = hygiene.counts(rows)
    note = hygiene.cleanup_note(rows)
    payload = {
        "server": facts,
        "projects": [
            {"id": entry.id, "name": entry.name, "path": str(entry.path)} for entry in entries
        ],
        "sessions": {state: count for state, count in found.items()},
        "cleanup": len(hygiene.cleanup(rows)),
        "cleanup_note": note,
        "hint": "chassis sessions close --stale" if note else None,
    }
    if args.json:
        output.emit_json(payload)
        return common.EXIT_OK if facts["running"] else common.EXIT_NOT_RUNNING
    if not facts["running"]:
        output.emit([("stopped", "server", "not running; start it with `chassis start`")])
    else:
        uptime = facts.get("uptime_s")
        up = f"  up {common.duration(float(uptime))}" if isinstance(uptime, (int, float)) else ""
        pid = f"pid {facts['pid']}" if facts.get("pid") else "pid ?"
        output.emit(
            [
                (
                    "running",
                    "server",
                    f"{pid}  port {facts['port']}{up}  {facts['url']}",
                )
            ]
        )
    names = ", ".join(entry.name for entry in entries) or "none"
    sessions_text = ", ".join(f"{count} {state}" for state, count in sorted(found.items()) if count)
    output.emit(
        [
            ("ok", "projects", f"{len(entries)}  {names}"),
            ("ok", "sessions", sessions_text or "none"),
        ]
    )
    if note:
        output.emit([("warn", "clean", f"{note} — clean with `chassis sessions close --stale`")])
    return common.EXIT_OK if facts["running"] else common.EXIT_NOT_RUNNING


def _warn_missing_dependencies() -> None:
    """One WARNING when a declared dependency is not installed.

    A stale editable install is invisible until a feature imports the missing module; the line in
    ``server.log`` names it at start instead.
    """
    from .. import selfcheck

    missing = selfcheck.missing_dependencies()
    if missing:
        logs.event(
            "server",
            "deps.missing",
            level=logging.WARNING,
            missing=", ".join(missing),
        )


def serve_foreground(port: int | None, log_level: str | None = None) -> int:
    from ..connections.catalog import ConnectionCatalog
    from ..projects.hub import Hub
    from ..projects.service import open_registry
    from ..server import create_server_app
    from ..usage.service import UsageService

    level = (
        userdirs.INTERNAL_LOG_LEVELS[userdirs.log_level_choice(log_level) or "info"]
        if log_level is not None
        else userdirs.server_log_level()
    )
    logs.configure(level)
    # Never in the folder it was started from: that may be a project, and a relative PATH entry (or
    # Windows, by itself) would find programs there.
    os.chdir(userdirs.neutral_dir())
    _warn_missing_dependencies()
    # uvicorn knows debug/info/warning only; ai_supp is ours and runs uvicorn at debug.
    uvicorn_level = "debug" if level == "ai_supp" else level

    wanted = userdirs.server_port() if port is None else port
    try:
        socks = _bind(wanted)
    except OSError as exc:
        output.emit([("error", "serve", f"cannot listen on port {wanted}: {exc.strerror}")])
        return common.EXIT_ERROR
    except RuntimeError as exc:
        output.emit([("error", "serve", str(exc))])
        return common.EXIT_ERROR
    actual = socks[0].getsockname()[1]
    try:
        settings = AppSettings(port=actual)
        state_dir = cast(Path, settings.state_dir)
        userdirs.private_dir(state_dir)
        settings.token_hash = ensure_token_hash(state_dir)
        catalog = ConnectionCatalog(settings.connections_file)
        usage = UsageService(
            catalog,
            statusline_file=settings.statusline_file,
            store_file=state_dir / "usage.json",
        )
        registry = open_registry(cast(Path, settings.config_dir) / "projects.toml")
        registry.store_missing_ids()  # once per start: the id a folder carries, when free
        hub = Hub(
            settings,
            registry,
            catalog,
            usage,
        )
        key = secrets.token_hex(32)
        app = create_server_app(settings, hub, server_key=key)
        write_server_file(state_dir, actual, key=key)
        output.emit([("running", "serve", launcher.ui_url(actual))])
        _serve(app, socks, uvicorn_level)
        _push_on_stop(settings, hub)
    finally:
        remove_server_file(cast(Path, AppSettings().state_dir))
        for sock in socks:
            sock.close()
    return 0


def _push_on_stop(settings: AppSettings, hub: object) -> None:
    """At stop: ``[memory] push = "on-stop"`` pushes every memory repo (``origin`` and the backup
    repository); ``backup_dir`` gets the backup file whatever the push mode."""
    from ..memory import backup, sync

    config_dir = cast(Path, settings.config_dir)
    prefs = userdirs.memory_settings(tomlfile.read(config_dir / "config.toml"))
    user = UserMemory(config_dir / "memory", cast(Path, settings.state_dir))
    entries = hub.registry.list()  # type: ignore[attr-defined]
    if prefs["push"] == "on-stop":
        directories = [user.directory]
        for entry in entries:
            try:
                meta = resolve_meta(entry.path)
            except DiscoveryError:
                continue
            if meta is not None:
                directories.append(meta)
        for directory in directories:
            if (directory / ".git").exists() and sync.remote_url(directory):
                result = sync.push(directory)
                if not result["ok"]:
                    print(
                        f"chassis: {directory.name} not pushed: {result['error']}", file=sys.stderr
                    )
        if prefs["backup"]:
            for row in backup.push_all(
                backup.stores(user, entries), prefs["backup"], settings.state_dir
            ):
                if not row["ok"]:
                    print(f"chassis: {row['name']} not backed up: {row['error']}", file=sys.stderr)
    if prefs["backup_dir"]:
        error = backup.write_local_copy(
            backup.stores(user, entries), Path(prefs["backup_dir"]).expanduser()
        )
        if error:
            print(f"chassis: backup file not written: {error}", file=sys.stderr)


def _port_held(exc: OSError) -> bool:
    """Whether *exc* is a bind error on a port another socket already holds.

    On Windows an exclusive bind (``SO_EXCLUSIVEADDRUSE``) to a held port fails with
    ``WSAEACCES`` (10013); ``WSAEADDRINUSE`` (10048) is the usual error.
    """
    if exc.errno == errno.EADDRINUSE:
        return True
    return sys.platform == "win32" and getattr(exc, "winerror", None) in (10013, 10048)


def _listen(family: socket.AddressFamily, address: str, port: int) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((address, port))
        sock.listen(common.LISTEN_BACKLOG)
    except OSError:
        sock.close()
        raise
    return sock


def _bind(port: int) -> list[socket.socket]:
    """Loopback only: ``127.0.0.1`` and, on the same port, ``::1`` (``chassis.localhost`` may
    resolve to either). Without IPv6 the server runs on ``127.0.0.1`` alone, and says so.

    ``[::1]`` held by another program stops the start: the URLs use ``chassis.localhost``, which
    resolves to ``::1`` first, so that program would receive the login codes.
    """
    v4 = _listen(socket.AF_INET, common.HOST, port)
    actual = v4.getsockname()[1]
    try:
        v6 = _listen(socket.AF_INET6, common.HOST_V6, actual)
    except OSError as exc:
        if _port_held(exc):
            v4.close()
            raise RuntimeError(
                f"[::1]:{actual} is already in use by another program: "
                "chassis will not start, its address could reach it"
            ) from exc
        logs.event(
            "server",
            "ipv6.off",
            level=logging.WARNING,
            reason=exc.strerror or type(exc).__name__,
            note="listening on 127.0.0.1 only",
        )
        return [v4]
    return [v4, v6]


GRACEFUL_SHUTDOWN_S = 2


SECRET_QUERY = re.compile(r"([?&](?:code|token))=[^&\s]*")


class StopGate:
    """ASGI wrapper. While ``draining`` (a controlled stop is running) every write except the
    server's own answers 503 and the rest still works; once ``stopping``, every request is
    answered 404 at once."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.stopping = False
        self.draining = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.draining and scope["type"] == "http" and _refused_while_draining(scope):
            body = b'{"detail":"chassis is shutting down"}'
            headers = [(b"content-type", b"application/json"), (b"content-length", b"37")]
            await send({"type": "http.response.start", "status": 503, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return
        if not self.stopping or scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1001})
            return
        await send(
            {
                "type": "http.response.start",
                "status": 404,
                "headers": [(b"content-type", b"text/plain"), (b"content-length", b"9")],
            }
        )
        await send({"type": "http.response.body", "body": b"not found"})


def _refused_while_draining(scope: Scope) -> bool:
    """New messages, sessions, approvals and every other write; reads and ``/api/server/*`` pass."""
    return scope["method"] not in ("GET", "HEAD", "OPTIONS") and not scope["path"].startswith(
        "/api/server/"
    )


class QuietAccessFilter(logging.Filter):
    """Drop access lines of successful GETs (UI polling); keep writes, websockets and errors."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple) or len(args) < 5:
            return True
        if isinstance(args[2], str):  # never log a login code or a token
            record.args = (args[0], args[1], SECRET_QUERY.sub(r"\1=<hidden>", args[2]), *args[3:])
        method, status = args[1], args[4]
        return not (method == "GET" and isinstance(status, int) and status < 400)


def uvicorn_keeps_access_log(level: str) -> bool:
    """Whether uvicorn's own access log should be on for a chassis log level.

    Only at ``info``, where the quiet filter drops successful GETs. At ``debug`` and ``ai_supp``
    it is off: it prints the full URL, and chassis accepts a one-time login code in the
    query, which must never reach ``server.log``. The chassis middleware logs the requests instead
    (without the query string) at ``ai_supp``.
    """
    return level == "info"


def _serve(app: FastAPI, socks: list[socket.socket], log_level: str = "info") -> None:
    if uvicorn_keeps_access_log(log_level):
        logging.getLogger("uvicorn.access").addFilter(QuietAccessFilter())
    gate = StopGate(app)
    config = uvicorn.Config(
        gate,
        host=common.HOST,
        port=socks[0].getsockname()[1],
        log_level=log_level,
        access_log=uvicorn_keeps_access_log(log_level),
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
    )
    server = uvicorn.Server(config)
    handle_exit = server.handle_exit

    def exit_now() -> None:
        gate.stopping = True
        server.should_exit = True

    stopper = Stopper(
        app.state.hub,
        app.state.events_broker,
        drain=lambda: setattr(gate, "draining", True),
        exit_now=exit_now,
    )

    def on_signal(sig: int, frame: FrameType | None) -> None:
        stopper.write_pending()
        gate.stopping = True
        handle_exit(sig, frame)

    server.handle_exit = on_signal  # type: ignore[method-assign]
    app.state.stopper = stopper
    app.state.is_stopping = lambda: gate.stopping or server.should_exit
    server.run(sockets=socks)
