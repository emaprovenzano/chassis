"""The one server per user: wires the features, the login and the dispatch to project apps.

Global routes live under ``/api`` (``/api/projects``, ``/api/events``, ``/api/me``...). Every
route of a project is reachable under ``/api/p/<id>/...`` and ``/ws/p/<id>/...``: the request
is handed, with the prefix removed, to the app of that project.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI

from .app import mount_ui
from .appsettings.logins import router as logins_router
from .appsettings.router import router as appsettings_router
from .connections.router import router as connections_router
from .connections.service import ConnectionService
from .core import userdirs
from .core.auth import CodeStore, SessionStore, ensure_token_hash
from .core.config import AppSettings
from .core.reqlog import RequestLogMiddleware, client_log_router, log_refusals
from .core.security import SecurityMiddleware
from .core.userdirs import CONFIG_FILE
from .events.broker import EventsBroker
from .events.router import router as events_router
from .events.service import EVENTS_INTERVAL_S, EVENTS_POLL_S, HEARTBEAT_S, snapshot
from .memory.autosync import start_user_memory_checks
from .memory.backup_router import router as memory_backup_router
from .memory.user_router import router as user_memory_router
from .memory.usermem import UserMemory
from .projects.dispatch import ProjectDispatch
from .projects.hub import Hub
from .projects.router import router as projects_router


def create_server_app(
    app_settings: AppSettings,
    hub: Hub,
    *,
    ui_dir: Path | None = None,
    sessions: SessionStore | None = None,
    codes: CodeStore | None = None,
    server_key: str | None = None,
) -> FastAPI:
    """The server app: login middleware, project dispatch, global routes, UI."""
    # the e2e server sets CHASSIS_TEST_ROOT, and must then reach no real user file.
    userdirs.check_test_isolation(userdirs.app_settings_paths(app_settings))
    state_dir = cast(Path, app_settings.state_dir)
    app = FastAPI(title="chassis")
    log_refusals(app)
    # The host lifespan keeps every project app's own lifespan alive: the MCP
    # endpoint starts its session managers there, and nothing else would run them.
    previous_lifespan = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(host: Any) -> AsyncIterator[Any]:
        async with hub.lifespan(), previous_lifespan(host) as state:
            await hub.resume_extractions()
            yield state

    app.router.lifespan_context = lifespan
    app.add_middleware(ProjectDispatch, hub=hub)
    login_sessions = sessions or SessionStore(state_dir)
    app.add_middleware(
        SecurityMiddleware,
        port=app_settings.port,
        token_hash=app_settings.token_hash or ensure_token_hash(state_dir),
        sessions=login_sessions,
        codes=codes or CodeStore(state_dir),
        canonical_host=userdirs.ui_host(),
        server_key=server_key,
    )
    app.add_middleware(RequestLogMiddleware)

    user = UserMemory(cast(Path, app_settings.config_dir) / "memory", state_dir)
    app.state.hub = hub
    app.state.app_settings = app_settings
    app.state.user_memory = user
    # The same store the login middleware reads: the login routes list and end those sessions.
    app.state.login_sessions = login_sessions
    # The connections are the user's, shared by every project: the onboarding connects an agent
    # before any project exists, so the catalog is also served at the server level.
    app.state.connection_service = ConnectionService(hub.catalog)
    # The agents' CLIs update check: the same one the projects' hub started.
    app.state.harness_updates = hub.updates
    start_user_memory_checks(user, app_settings.config_dir)
    app.state.events_broker = EventsBroker(
        lambda: snapshot(hub, user),
        interval_s=EVENTS_INTERVAL_S,
        heartbeat_s=HEARTBEAT_S,
        wake_s=EVENTS_POLL_S,
    )
    for router in (
        client_log_router,
        appsettings_router,
        logins_router,
        user_memory_router,
        memory_backup_router,
        connections_router,
        projects_router,
        events_router,
    ):
        app.include_router(router)
    mount_ui(app, ui_dir)
    return app


__all__ = ["CONFIG_FILE", "create_server_app"]
