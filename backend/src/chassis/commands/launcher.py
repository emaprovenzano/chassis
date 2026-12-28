"""The ``chassis`` command: start the server if needed, register the project, log in, open it."""

from __future__ import annotations

import http.client
import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable
from pathlib import Path

from .. import appcheck, appwindow, instructions
from ..core import inotify, tomlfile, userdirs
from ..core.auth import (
    BROWSER_CODE_TTL_S,
    CodeStore,
    SessionStore,
    cli_session,
    ensure_token_hash,
)
from ..core.discovery import DiscoveryError, discover_root, resolve_meta
from ..core.procs import group_kwargs, pid_alive, python_module
from ..core.security import cookie_name
from ..projects.service import ProjectEntry, ProjectRegistry, open_registry
from ..window import SERVER_FILE, OpenFailed, open_url, running_port
from . import output

HOST = "127.0.0.1"
LOG_FILE = "server.log"
START_TIMEOUT_S = 15.0
STOP_TIMEOUT_S = 8.0
#: A controlled stop may extract for 60 s, cancel turns and close the engines.
CONTROLLED_STOP_TIMEOUT_S = 90.0
SHUTDOWN_REQUEST_S = 2.0
#: 0 ok, 1 error, 2 usage or discovery, 3 the server is not running.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_RUNNING = 3


def state_dir() -> Path:
    return userdirs.state_dir()


def registry() -> ProjectRegistry:
    return open_registry(userdirs.projects_file())


# -- the server process -----------------------------------------------------


def start_detached(port: int | None, log_level: str | None = None) -> None:
    """Run ``chassis serve`` in the background, its output going to ``server.log``."""
    state = userdirs.private_dir(state_dir())
    argv = python_module("chassis.cli", "serve")
    if port is not None:
        argv += ["--port", str(port)]
    if log_level is not None:
        argv += ["--log", log_level]
    fd = os.open(state / LOG_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            argv,
            stdin=subprocess.DEVNULL,
            stdout=fd,
            stderr=subprocess.STDOUT,
            cwd=userdirs.neutral_dir(),
            **group_kwargs(detached=True),
        )
    finally:
        os.close(fd)


def ensure_server(
    port: int | None,
    *,
    log_level: str | None = None,
    spawn: Callable[[int | None], None] | None = None,
    timeout_s: float = START_TIMEOUT_S,
) -> int:
    """The port of the running server; it is started (detached) when none runs."""
    found = running_port(state_dir())
    if found is not None:
        return found
    if spawn is not None:
        spawn(port)
    else:
        start_detached(port, log_level)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        found = running_port(state_dir())
        if found is not None:
            return found
        time.sleep(0.2)
    raise RuntimeError(f"the server did not start; see {state_dir() / LOG_FILE}")


def ui_url(port: int, path: str = "/") -> str:
    """The URL of the UI: ``chassis.localhost`` (or ``127.0.0.1`` with ``server.ip_urls``)."""
    return f"http://{userdirs.ui_host()}:{port}{path}"


def server_facts(state: Path | None = None) -> dict[str, object]:
    """What the state files say about the running server: ``running`` plus pid, port, uptime."""
    directory = state or state_dir()
    port = running_port(directory)
    if port is None:
        return {"running": False}
    pid: int | None = None
    started_at: float | None = None
    try:
        data = json.loads((directory / SERVER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        pid = data.get("pid") if isinstance(data.get("pid"), int) else None
        raw_start = data.get("started_at")
        started_at = float(raw_start) if isinstance(raw_start, (int, float)) else None
    uptime = None if started_at is None else max(0.0, time.time() - started_at)
    return {
        "running": True,
        "port": port,
        "pid": pid,
        "uptime_s": uptime,
        "url": ui_url(port),
    }


def status() -> int:
    """``chassis status`` without the session summary: kept for callers that only want the port."""
    facts = server_facts()
    if not facts["running"]:
        output.emit([("stopped", "server", "not running")])
        return EXIT_NOT_RUNNING
    output.emit([("running", "server", f"port {facts['port']}  {facts['url']}")])
    return EXIT_OK


def _ask_shutdown(port: int, force: bool, cookie: str) -> tuple[int, list[dict[str, str]]] | None:
    """Ask the server to stop through its own API: ``(status, working sessions)``.

    202 accepted; 409 sessions are working and nothing stopped (``force`` closes them);
    ``None`` when the server could not be asked. The cookie is a CLI session's, made by the caller.
    """
    try:
        conn = http.client.HTTPConnection(HOST, port, timeout=SHUTDOWN_REQUEST_S)
        try:
            path = "/api/server/shutdown" + ("?force=true" if force else "")
            conn.request("POST", path, headers={"Cookie": cookie})
            response = conn.getresponse()
            body = response.read()
            sessions: list[dict[str, str]] = []
            if response.status == 409:
                sessions = json.loads(body).get("sessions", [])
            return response.status, sessions
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None


def _stop_step(port: int, cookie: str) -> str | None:
    """The step of a stop in progress as a line (``extracting 1/3``), or ``None``."""
    try:
        conn = http.client.HTTPConnection(HOST, port, timeout=SHUTDOWN_REQUEST_S)
        try:
            conn.request("GET", "/api/server/working", headers={"Cookie": cookie})
            state = json.loads(conn.getresponse().read()).get("stopping")
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None
    if not isinstance(state, dict):
        return None
    if state.get("phase") == "extracting":
        return f"extracting memory {state.get('done')}/{state.get('total')}"
    return {"cancelling": "cancelling running turns", "closing": "closing sessions"}.get(
        str(state.get("phase"))
    )


def working_sessions(port: int) -> list[dict[str, str]] | None:
    """The sessions in a turn of the server on *port*; ``None`` when it cannot be asked."""
    try:
        with cli_session(state_dir()) as secret:
            conn = http.client.HTTPConnection(HOST, port, timeout=SHUTDOWN_REQUEST_S)
            try:
                conn.request(
                    "GET",
                    "/api/server/working",
                    headers={"Cookie": f"{cookie_name(port)}={secret}"},
                )
                found = json.loads(conn.getresponse().read()).get("sessions")
            finally:
                conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return found if isinstance(found, list) else None


def stop_request(port: int) -> bool:
    """Start a forced controlled stop of the server on *port* (the window did the asking)."""
    with cli_session(state_dir()) as secret:
        reply = _ask_shutdown(port, True, f"{cookie_name(port)}={secret}")
    return reply is not None and reply[0] == 202


def _working_lines(sessions: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    return [
        ("warn", "session", f"Session {s.get('title') or '-'} ({s.get('id')}) is working")
        for s in sessions
    ]


def stop(force: bool = False) -> int:
    """Stop the running server; stopping nothing is a success and says so.

    The server stops in a controlled way: sessions in a turn refuse it unless *force*;
    a terminal is asked, anything else exits 1.
    """
    state = state_dir()
    port = running_port(state)
    if port is None:
        output.emit([("stopped", "server", "was not running")])
        return EXIT_OK
    try:
        pid = int(json.loads((state / SERVER_FILE).read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        output.emit([("error", "server", "could not signal the server")])
        return EXIT_ERROR
    with cli_session(state) as secret:
        cookie = f"{cookie_name(port)}={secret}"
        reply = _ask_shutdown(port, force, cookie)
        if reply is not None and reply[0] == 409:
            output.emit(_working_lines(reply[1]))
            if not sys.stdin.isatty():
                output.emit([("warn", "server", "not stopped; use `chassis stop --force`")])
                return EXIT_ERROR
            from . import common

            answer = common.ask("Stop anyway? They will be closed forcibly [y/N] ")
            if answer.strip().lower() not in ("y", "yes"):
                output.emit([("warn", "server", "not stopped")])
                return EXIT_ERROR
            reply = _ask_shutdown(port, True, cookie)
        timeout = CONTROLLED_STOP_TIMEOUT_S
        if reply is None or reply[0] != 202:  # the signal is only the fallback
            timeout = STOP_TIMEOUT_S
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                output.emit([("error", "server", "could not signal the server")])
                return EXIT_ERROR
        # The port closes first; the server is stopped when its process is gone, after its engines.
        deadline = time.monotonic() + timeout
        shown = ""
        while time.monotonic() < deadline:
            if not pid_alive(pid):
                output.emit([("stopped", "server", f"pid {pid} stopped")])
                return EXIT_OK
            step = _stop_step(port, cookie) if reply is not None and reply[0] == 202 else None
            if step and step != shown:
                shown = step
                output.emit([("ok", "stop", step)])
            time.sleep(0.2)
    output.emit([("warn", "server", f"pid {pid} is still stopping")])
    return EXIT_ERROR


def revoke_logins() -> None:
    """``chassis token --reset``: every browser session ends, codes not used yet with them, and the
    server token is replaced."""
    CodeStore(state_dir()).clear()
    SessionStore(state_dir()).revoke_all()
    path = state_dir() / "token.sha256"
    path.unlink(missing_ok=True)
    ensure_token_hash(state_dir())


# -- finding the project to open --------------------------------------------


def find_project(reg: ProjectRegistry, root_flag: Path | None, cwd: Path) -> ProjectEntry | None:
    """The registered project of this folder, or None for the Home page.

    Opening never sets up or registers anything: that is ``chassis init`` or the UI. A folder
    that moved is the same project (its memory carries the id): the entry follows it and says so.
    A copy of a registered project is not that project: it is added as a new one from the app.
    """
    try:
        root = discover_root(root_flag, None, cwd)
        meta = resolve_meta(root)
    except DiscoveryError:
        return None
    if meta is None:
        return None
    found = reg.find(root)
    if found is None or found.kind == "copy":
        return None
    if found.kind == "same":
        return found.entry
    updated = reg.relocate(found.entry.id, root)
    output.emit([("ok", "project moved", f"{updated.name}: {found.entry.path} -> {updated.path}")])
    return updated


def refresh_instructions(entry: ProjectEntry) -> None:
    """Regenerate ``<root>/.chassis/instructions.md`` (built-in text plus project settings)."""
    try:
        meta = resolve_meta(entry.path)
        if meta is not None and meta.is_dir():
            instructions.write(entry.path, meta)
    except DiscoveryError:
        return


def open_ui(port: int, entry: ProjectEntry | None, *, browser: bool, login: bool = True) -> str:
    """Open the UI (a project tab, or Home) logged in by a one-time code; returns the clean URL."""
    path = f"/p/{entry.id}" if entry else "/"
    clean = ui_url(port, path)
    if login:
        open_url(clean, not browser, login=True)
    return clean


def app_preflight(browser: bool) -> bool:
    """False, after saying what is missing, when the app is the way in but cannot load (§1)."""
    if browser or not appwindow.available():
        return True
    row = appcheck.preflight()
    if row is not None:
        output.emit([row])
    return row is None


def open_failed(failed: OpenFailed, *, stop_server: bool) -> int:
    """Report an open that did not happen. The app failing stops the server this command started
    (never left running with no way in); a missing browser leaves it running, and the address
    with its login code (valid for ``BROWSER_CODE_TTL_S`` s) is printed instead."""
    if failed.app:
        reason, _, log = str(failed).partition(" (log: ")
        lines = ["the app did not start:", *textwrap.wrap(reason, appcheck.WRAP)]
        if log:
            lines.append(f"log: {log.rstrip(')')}")
        lines.append(f"use chassis in your browser instead: {appcheck.BROWSER_CMD}")
        output.emit([("error", "app", output.block("app", lines))])
        if stop_server:
            stop(force=True)
    else:
        lines = [f"{failed}. Open this address in your browser:"]
        after = [
            f"The login code in it works for {BROWSER_CODE_TTL_S} s; "
            "`chassis open` makes a new one."
        ]
        output.emit([("warn", "open", output.block("open", lines, bare=failed.url, after=after))])
    return EXIT_ERROR


def launch(
    root_flag: Path | None,
    port: int | None,
    *,
    browser: bool = False,
    no_browser: bool = False,
    log_level: str | None = None,
    cwd: Path | None = None,
) -> int:
    reg = registry()
    entry = find_project(reg, root_flag, cwd or Path.cwd())
    if entry is not None:
        refresh_instructions(entry)
    if log_level is not None:
        tomlfile.update(
            userdirs.config_dir(),
            userdirs.config_dir() / "config.toml",
            {"server": {"log_level": log_level}},
        )
    if not no_browser and not app_preflight(browser):
        return EXIT_ERROR
    started = running_port(state_dir()) is None
    if started:
        row = inotify.row()
        if row is not None and row[0] == "warn":
            output.emit([row])
    try:
        actual = ensure_server(port, log_level=log_level)
    except RuntimeError as exc:
        output.emit([("error", "server", str(exc))])
        return EXIT_ERROR
    try:
        url = open_ui(actual, entry, browser=browser, login=not no_browser)
    except OpenFailed as failed:
        return open_failed(failed, stop_server=started)
    output.emit([("ok", "open", url)])
    return EXIT_OK


def open_running(root_flag: Path | None, *, browser: bool, cwd: Path | None = None) -> int:
    """``chassis open``: like ``chassis start`` but never starts the server."""
    port = running_port(state_dir())
    if port is None:
        output.emit([("stopped", "server", "not running; start it with `chassis start`")])
        return EXIT_NOT_RUNNING
    entry = find_project(registry(), root_flag, cwd or Path.cwd())
    if not app_preflight(browser):
        return EXIT_ERROR
    try:
        url = open_ui(port, entry, browser=browser)
    except OpenFailed as failed:
        return open_failed(failed, stop_server=False)
    output.emit([("ok", "open", url)])
    return EXIT_OK
