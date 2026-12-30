"""FastAPI application factory."""

from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from . import instructions
from .appearance import SettingsStore, create_settings_router
from .attachments.router import router as attachments_router
from .attachments.service import Attachments
from .channels.gates import GateService
from .channels.repository import ChannelStore
from .channels.router import router as channels_router
from .channels.service import ChannelService
from .connections.catalog import ConnectionCatalog
from .connections.router import router as connections_router
from .connections.service import ConnectionService
from .core import userdirs
from .core.config import Settings
from .core.reqlog import RequestLogMiddleware, log_refusals
from .core.security import SecurityMiddleware, hash_token
from .core.userdirs import CONFIG_FILE, user_name
from .engines.acp import AcpEngine
from .engines.base import Engine
from .external import ExternalSessions
from .extraction.service import ExtractionService, choose_model
from .files.router import router as files_router
from .files.service import Files
from .gather.router import router as gather_router
from .gather.service import GatherService
from .mcp_http import McpTokenStore, mount_mcp
from .memory.autosync import install as install_auto_push
from .memory.autosync import start_check
from .memory.repository import commit_settings
from .memory.router import router as memory_router
from .memory.service import MemoryStack
from .memory.usermem import UserMemory
from .project_router import create_project_router
from .runs.registry import RunRegistry
from .runs.router import router as runs_router
from .sessions.manager import SessionManager
from .sessions.router import router as sessions_router
from .usage.router import create_usage_router
from .usage.service import UsageService

UI_DIR_ENV = "CHASSIS_UI_DIR"
PACKAGED_UI = Path(__file__).parent / "static"
SPA_EXCLUDED = frozenset({"api", "ws", "mcp"})
UI_MISSING_PAGE = (
    "<!doctype html><title>chassis</title>"
    "<h1>UI not built</h1><p>Run <code>scripts/build-ui.sh</code> "
    "in backend/, then restart chassis.</p>"
)
# An agent's markdown image must never fetch an external host.
# 'unsafe-eval' is needed by pywebview's JS bridge (it evaluates its API with eval; without it
# window.pywebview.api never reaches Python). data: fonts are the @fontsource files Vite inlines.
# 'unsafe-inline' styles for the inline ``style=`` attributes; ``frame-src`` and ``frame-ancestors``
# 'self' for the project iframe in Shell.tsx. No other widening.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-eval'; img-src 'self' data: blob:; "
    "font-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
    "frame-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'"
)


def find_ui_dir() -> Path | None:
    """``CHASSIS_UI_DIR`` (development), then the UI shipped inside the package."""
    configured = os.environ.get(UI_DIR_ENV, "").strip()
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(PACKAGED_UI)
    return next((c for c in candidates if (c / "index.html").is_file()), None)


log = logging.getLogger(__name__)


def start_memory_checks(stack: MemoryStack, config_dir: Path | None) -> None:
    """At mount: commit edits made outside chassis, fetch the remote, arm ``push = "auto"``."""
    if config_dir is not None:
        install_auto_push(config_dir / CONFIG_FILE)
    if not stack.meta_dir.is_dir():
        return
    try:
        stack.store.capture_external()
    except Exception:  # the memory check must not stop a project from mounting
        log.exception("memory check at start failed")
    start_check(stack.meta_dir, stack.lock_path)


def attach_extraction(
    target: FastAPI,
    manager: SessionManager,
    settings: Settings,
    catalog: ConnectionCatalog,
    stack: MemoryStack,
) -> None:
    """The end-of-session extraction of this project, and the idle timers that feed it.

    The idle task starts with the project's app, not with its first live session: a mounted
    project with only restorable orchestrators must still extract them after their idle time.
    """
    config_dir = settings.app.config_dir or userdirs.config_dir()
    service = ExtractionService(
        runs_dir=settings.runs_dir,
        state_dir=settings.state_dir,
        meta_dir=settings.meta_dir,
        staging=stack.staging,
        store=stack.store,
        config_file=config_dir / CONFIG_FILE,
        choose=lambda connection, model: choose_model(catalog, connection, model),
        open_engine=manager.open_headless,
        is_busy=manager.is_busy,
        is_worker=manager.is_worker,
        stack=stack,
    )
    manager.attach_extraction(service)
    target.state.extraction = service
    previous = target.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(host: Any) -> AsyncIterator[Any]:
        async with previous(host) as state:
            manager.start_idle()
            try:
                yield state
            finally:
                await manager.stop_idle_task()

    target.router.lifespan_context = lifespan


def attach_gather(
    target: FastAPI,
    manager: SessionManager,
    settings: Settings,
    catalog: ConnectionCatalog,
    stack: MemoryStack,
) -> None:
    """``chassis context`` for the project home: the model is the extraction one."""
    config_dir = settings.app.config_dir or userdirs.config_dir()
    target.state.gather = GatherService(
        root=settings.root,
        meta_dir=settings.meta_dir,
        state_dir=settings.state_dir,
        store=stack.store,
        staging=stack.staging,
        user=UserMemory.default(),
        claude_dir=settings.claude_dir,
        config_file=config_dir / CONFIG_FILE,
        choose=lambda connection, model: choose_model(catalog, connection, model),
        open_engine=manager.open_headless,
    )


def _registry_entry_of(settings: Settings, project_id: str | None) -> Any:
    """A lookup of this project's registry entry, read at each use.

    ``None`` for a single-project app (no registry): the gate then runs as before.
    """
    if project_id is None:
        return None
    registry_file = cast(Path, settings.app.config_dir) / "projects.toml"

    def entry() -> Any:
        from .projects import service as projects_service
        from .projects.errors import ProjectNotFound

        try:
            return projects_service.open_registry(registry_file).get(project_id)
        except ProjectNotFound:
            return None

    return entry


def mount_project(
    target: FastAPI,
    settings: Settings,
    *,
    catalog: ConnectionCatalog | None = None,
    engine: Engine | None = None,
    session_manager: SessionManager | None = None,
    usage_service: UsageService | None = None,
    project_id: str | None = None,
    other_projects: Callable[[], tuple[Path, ...]] | None = None,
    project_channels: Any = None,
) -> None:
    """Add the routes of one project (everything under ``/api`` and ``/ws``) to *target*."""
    connection_catalog = catalog or ConnectionCatalog(settings.connections_file)
    external = ExternalSessions(
        settings.root,
        settings.claude_dir,
        settings.runs_dir,
        connection_catalog.context_window,
        hidden_file=settings.state_dir / "external-hidden.json",
        forgotten_file=settings.state_dir / "external-forgotten.json",
    )
    registry = RunRegistry(
        settings.runs_dir,
        connection_catalog.context_window,
        external,
        connection_catalog.resume_command,
    )
    settings_store = SettingsStore(
        settings.meta_dir, cast(Path, settings.app.config_dir) / "config.toml"
    )
    if settings.meta_dir.is_dir():
        # A new chassis version may ship new built-in instructions: every project the server
        # mounts gets them, not only the one `chassis start` opens.
        instructions.write(settings.root, settings.meta_dir)
    staging_db = settings.state_dir / "staging.sqlite"

    usage = usage_service or UsageService(
        connection_catalog,
        statusline_file=settings.statusline_file,
        store_file=settings.state_dir / "usage.json",
    )
    attachments = Attachments(settings.state_dir, registry.runs_dir)
    attachments.prune_old()
    target.state.attachments = attachments
    mcp = mount_mcp(target, McpTokenStore(), project_channels=project_channels is not None)
    mcp_url = (
        f"http://127.0.0.1:{settings.port}/mcp/p/{project_id}/"
        if project_id
        else f"http://127.0.0.1:{settings.port}/mcp/"
    )
    manager = session_manager or SessionManager(
        registry=registry,
        catalog=connection_catalog,
        mcp=mcp,
        mcp_url=mcp_url,
        cwd=settings.root,
        engine=engine if engine is not None else AcpEngine(connection_catalog.harness_table()),
        usage=usage,
        meta_dir=settings.meta_dir,
        entry_of=_registry_entry_of(settings, project_id),
        other_projects=other_projects,
        attachments=attachments,
    )
    target.state.session_manager = manager
    target.state.project_id = project_id
    target.state.connection_catalog = connection_catalog
    target.state.usage_service = usage
    target.state.external_sessions = external
    target.state.run_registry = registry
    target.state.settings = settings
    channels = ChannelService(
        store=ChannelStore(settings.state_dir / "channels.sqlite"),
        manager=manager,
        root=settings.root,
        config_file=cast(Path, settings.app.config_dir) / CONFIG_FILE,
    )
    gates = GateService(
        manager=manager,
        meta_dir=settings.meta_dir,
        runs_dir=registry.runs_dir,
        channels=channels,
        entry_of=_registry_entry_of(settings, project_id),
    )
    manager.attach_channels(channels)
    if project_channels is not None:
        manager.attach_project_channels(project_channels)
    manager.attach_gates(gates)
    target.state.channels = channels
    target.state.project_channels = project_channels
    target.state.gates = gates
    target.state.mcp = mcp
    target.include_router(create_project_router(settings))
    target.include_router(runs_router)
    target.state.connection_service = ConnectionService(connection_catalog)
    target.include_router(connections_router)
    target.include_router(channels_router)
    target.include_router(sessions_router)
    target.include_router(attachments_router)
    target.include_router(create_usage_router(usage))
    target.include_router(
        create_settings_router(settings_store, lambda: commit_settings(target.state.memory.store))
    )
    target.state.files = Files(settings.root)
    target.include_router(files_router)
    target.state.memory = MemoryStack.create(settings.meta_dir, staging_db, settings.root)
    start_memory_checks(target.state.memory, settings.app.config_dir)
    attach_extraction(target, manager, settings, connection_catalog, target.state.memory)
    attach_gather(target, manager, settings, connection_catalog, target.state.memory)
    target.include_router(memory_router)
    target.include_router(gather_router)


def create_project_app(
    settings: Settings,
    *,
    catalog: ConnectionCatalog | None = None,
    engine: Engine | None = None,
    usage_service: UsageService | None = None,
    project_id: str | None = None,
    other_projects: Callable[[], tuple[Path, ...]] | None = None,
    project_channels: Any = None,
) -> FastAPI:
    """The routes of one project as an app of its own; the server dispatches to it."""
    app = FastAPI(title=f"chassis project {settings.root.name}")
    mount_project(
        app,
        settings,
        catalog=catalog,
        engine=engine,
        usage_service=usage_service,
        project_id=project_id,
        other_projects=other_projects,
        project_channels=project_channels,
    )
    log_refusals(app)
    return app


def create_app(
    settings: Settings,
    *,
    catalog: ConnectionCatalog | None = None,
    engine: Engine | None = None,
    session_manager: SessionManager | None = None,
    usage_service: UsageService | None = None,
    ui_dir: Path | None = None,
) -> FastAPI:
    """Build a single-project chassis app for *settings* (routes under ``/api``)."""
    # a test environment (CHASSIS_TEST_ROOT) must reach none of the user's real files.
    userdirs.check_test_isolation(userdirs.app_settings_paths(settings.app))
    app = FastAPI(title="chassis")
    app.add_middleware(
        SecurityMiddleware,
        port=settings.port,
        token_hash=settings.token_hash or hash_token(settings.token),
    )
    app.add_middleware(RequestLogMiddleware)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "root": str(settings.root),
            "meta_dir": str(settings.meta_dir),
        }

    @app.get("/api/me")
    def me() -> dict[str, str]:
        return {"name": user_name()}

    mount_project(
        app,
        settings,
        catalog=catalog,
        engine=engine,
        session_manager=session_manager,
        usage_service=usage_service,
    )
    mount_ui(app, ui_dir)
    return app


class SpaStaticFiles(StaticFiles):
    """Static UI whose deep links (``/p/<id>/s/<run>``) answer ``index.html``.

    Only extension-less paths outside ``api``/``ws``/``mcp`` fall back; a missing asset
    (``/x.js``) or an unknown API path stays a 404.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            path = path.replace("\\", "/")  # StaticFiles hands over an OS-native path (Windows: \\)
            first, _, _ = path.partition("/")
            last = path.rsplit("/", 1)[-1]
            if exc.status_code != 404 or first in SPA_EXCLUDED or "." in last:
                raise
            response = await super().get_response("index.html", scope)
        if response.headers.get("content-type", "").startswith("text/html"):
            # The page names the hashed bundle: it is asked again every load, so an update shows.
            response.headers["Cache-Control"] = "no-cache"
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response


def mount_ui(app: FastAPI, ui_dir: Path | None = None) -> None:
    """Serve the UI (static files, or a 503 page when it is not built)."""
    dist = ui_dir or find_ui_dir()
    if dist is not None:
        app.mount("/", SpaStaticFiles(directory=dist, html=True), name="frontend")
    else:

        @app.get("/{path:path}", include_in_schema=False)
        def ui_missing(path: str) -> HTMLResponse:
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            return HTMLResponse(UI_MISSING_PAGE, status_code=503)
