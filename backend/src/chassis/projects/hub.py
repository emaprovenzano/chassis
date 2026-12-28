"""The projects a server hosts: one app of routes (and one set of services) per project."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI

from ..app import create_project_app
from ..channels.projects import ProjectChannelService
from ..channels.service import ChannelStore
from ..connections.catalog import ConnectionCatalog
from ..core import tomlfile
from ..core.config import AppSettings, ProjectContext, Settings
from ..core.discovery import DiscoveryError, resolve_meta
from ..core.gitutil import repo_dirs, run_git
from ..core.project import METADATA_FILE
from ..core.userdirs import CONFIG_FILE
from ..engines.base import Engine
from ..engines.updates import HarnessUpdates
from ..extraction.service import PENDING_FILE
from ..gather.service import context_written
from ..memory.history import LOCK_FILE
from ..memory.service import todo_board
from ..runs.activity import project_activity
from ..usage.service import UsageService
from .errors import ProjectNotFound
from .leads import ProjectLeads
from .repository import ProjectEntry, ProjectRegistry

log = logging.getLogger("chassis.projects.hub")
SUMMARY_TTL_S = 10.0


class ProjectUnavailable(RuntimeError):
    """The project is registered but its folder or meta folder is gone."""


@dataclass
class ProjectRuntime:
    entry: ProjectEntry
    settings: Settings
    app: FastAPI
    slow: dict[str, Any] = field(default_factory=dict)
    slow_at: float = 0.0
    #: The task that keeps the app's lifespan open: the MCP session managers live
    #: there, and an anyio task group must be left by the task that entered it.
    task: asyncio.Task[None] | None = None
    stop: asyncio.Event | None = None
    #: Out of the hub before the server stops: its agents stop with it.
    released: bool = False


class Hub:
    def __init__(
        self,
        app_settings: AppSettings,
        registry: ProjectRegistry,
        catalog: ConnectionCatalog,
        usage: UsageService,
        engine: Engine | None = None,
    ) -> None:
        self.app_settings = app_settings
        self.registry = registry
        self.catalog = catalog
        self.usage = usage
        self.engine = engine
        #: Whether the agents' own CLIs have an update: checked at start, then daily.
        self.updates = HarnessUpdates(
            catalog.harness_table(),
            state_dir=cast(Path, self.app_settings.state_dir),
            on_updated=catalog.refresh_harness_models,
        )
        self._runtimes: dict[str, ProjectRuntime] = {}
        self._build_lock = threading.Lock()
        config_dir = cast(Path, self.app_settings.config_dir)
        self.project_leads = ProjectLeads(self)
        self.project_channels = ProjectChannelService(
            store=ChannelStore(cast(Path, self.app_settings.state_dir) / "project-channels.sqlite"),
            manager=self.project_leads,
            root=config_dir,
            config_file=config_dir / CONFIG_FILE,
        )

    @contextlib.asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """The host lifespan: every project app's lifespan runs while this one does.

        A project app is called directly (``ProjectDispatch``), so nothing would run its lifespan:
        the MCP endpoint starts its streamable session managers there, and without this the
        endpoint answers 500 ("Task group is not initialized"). Each app keeps its lifespan open in
        a task of its own, because an anyio task group must be left by the task that entered it.
        """
        # The model lists are refreshed in a thread: nothing at startup waits for it.
        self.catalog.refresh_models_in_background()
        # The agents' CLIs are checked for a new version in a thread too.
        self.updates.start()
        try:
            yield
        finally:
            self.updates.stop()
            runtimes = list(self._runtimes.values())
            # Engines first, while the apps still answer: sessions stay restorable, not closed.
            await asyncio.gather(
                *(
                    runtime.app.state.session_manager.shutdown()
                    for runtime in runtimes
                    if getattr(runtime.app.state, "session_manager", None) is not None
                ),
                return_exceptions=True,
            )
            for runtime in runtimes:
                if runtime.stop is not None:
                    runtime.stop.set()
            await asyncio.gather(
                *(runtime.task for runtime in runtimes if runtime.task is not None),
                return_exceptions=True,
            )

    def runtimes(self) -> list[ProjectRuntime]:
        return list(self._runtimes.values())

    def runtimes_with_runs(self) -> list[ProjectRuntime]:
        """The runtimes of every project that has run logs, built now if need be (a stop must
        extract a project whose tab was never opened since the server started)."""
        for entry in self.registry.list():
            try:
                state = Settings.of(self.app_settings, ProjectContext(entry.path)).state_dir
                if entry.is_available() and any((state / "runs").glob("*.jsonl")):
                    self.runtime(entry.id)
            except Exception:  # noqa: BLE001 - a broken project must not stop the others
                log.exception("project %s not built for the stop", entry.id)
        return self.runtimes()

    async def resume_extractions(self) -> None:
        """At start: the sessions a stop left unextracted are extracted first, in the background.

        Only the projects with a pending list are built; the others wait for their first use. A
        project whose id is refused (``DiscoveryError``) is skipped: the others still run.
        """
        for entry in self.registry.list():
            try:
                state = Settings.of(self.app_settings, ProjectContext(entry.path)).state_dir
            except DiscoveryError:
                continue
            if not entry.is_available() or not (state / PENDING_FILE).is_file():
                continue
            try:
                await self.runtime(entry.id).app.state.extraction.run_pending()
            except Exception:  # noqa: BLE001 - a broken project must not stop the server start
                log.exception("pending extraction of %s not resumed", entry.id)

    async def ensure_started(self, runtime: ProjectRuntime) -> None:
        """Keep *runtime*'s app lifespan open, once; the call waits until it has started."""
        if runtime.task is not None:
            return
        ready = asyncio.Event()
        stop = asyncio.Event()

        async def keep() -> None:
            async with contextlib.AsyncExitStack() as stack:
                await stack.enter_async_context(runtime.app.router.lifespan_context(runtime.app))
                ready.set()
                await stop.wait()
                # A forgotten runtime (trust changed, project moved or removed) leaves no agent
                # running with the old settings: its sessions stay restorable.
                manager = getattr(runtime.app.state, "session_manager", None)
                if runtime.released and manager is not None:
                    await manager.shutdown()

        runtime.stop = stop
        runtime.task = asyncio.create_task(keep(), name=f"chassis-runtime-{runtime.entry.id}")
        waiter = asyncio.ensure_future(ready.wait())
        await asyncio.wait({waiter, runtime.task}, return_when=asyncio.FIRST_COMPLETED)
        waiter.cancel()
        if not ready.is_set():
            # The lifespan failed before it started: raise it here, not a request that hangs.
            task, runtime.task, runtime.stop = runtime.task, None, None
            task.result()

    def _release(self, runtime: ProjectRuntime) -> None:
        """Let a forgotten runtime's lifespan end now (the task exits on its own loop)."""
        runtime.released = True
        if runtime.stop is not None:
            runtime.stop.set()
        runtime.task = None
        runtime.stop = None

    def runtime(self, ident: str) -> ProjectRuntime:
        """The runtime of a registered, available project; built on first use."""
        entry = self.registry.get(ident)  # ProjectNotFound
        if not entry.is_available():
            current = self._runtimes.pop(ident, None)
            if current is not None:
                self._release(current)
            raise ProjectUnavailable(ident)
        current = self._runtimes.get(ident)
        if current is not None and current.settings.root == entry.path.resolve():
            return current
        with self._build_lock:  # requests arrive in parallel: build each project once
            current = self._runtimes.get(ident)
            if current is not None and current.settings.root == entry.path.resolve():
                return current
            if current is not None:
                self._release(current)
            settings = Settings.of(self.app_settings, ProjectContext(entry.path))
            app = create_project_app(
                settings,
                catalog=self.catalog,
                engine=self.engine,
                usage_service=self.usage,
                project_id=ident,
                other_projects=lambda: tuple(
                    entry.path for entry in self.registry.list() if entry.id != ident
                ),
                project_channels=self.project_channels,
            )
            runtime = ProjectRuntime(entry, settings, app)
            self._runtimes[ident] = runtime
            return runtime

    def knows_token(self, ident: str, token: str | None) -> bool:
        """Whether *token* is a session's of this project; one that is not built has none."""
        runtime = self._runtimes.get(ident)
        return runtime is not None and runtime.app.state.mcp.tokens.resolve(token) is not None

    def forget(self, ident: str) -> None:
        runtime = self._runtimes.pop(ident, None)
        if runtime is not None:
            self._release(runtime)

    def runs_version(self, entry: ProjectEntry) -> str | None:
        """A digest of the project's runs that changes when the run list would.

        The event snapshot carries it, so an open project frame refetches ``/runs`` only when
        something changed instead of on a timer. ``None`` until the project has been used once.
        """
        runtime = self._runtimes.get(entry.id)
        if runtime is None:
            return None
        return cast(str | None, runtime.app.state.run_registry.runs_version())

    # -- what the cards, the switcher and the tab title show --------------

    def activity(self, entry: ProjectEntry) -> dict[str, Any] | None:
        try:
            runtime = self.runtime(entry.id)
        except (ProjectUnavailable, ProjectNotFound, DiscoveryError):
            return None
        registry = runtime.app.state.run_registry
        return project_activity(registry.list())

    def refusal(self, entry: ProjectEntry) -> dict[str, Any] | None:
        """Why the project cannot be opened, with its code, when the registry refuses it.

        ``hidden`` problems (a missing folder) are not a refusal: those cards already say so.
        """
        try:
            resolve_meta(entry.path)
            ProjectContext(entry.path)
        except DiscoveryError as exc:
            if exc.code:
                return {"code": exc.code, "params": exc.params}
        return None

    def summary(self, entry: ProjectEntry) -> dict[str, Any]:
        base: dict[str, Any] = {
            "id": entry.id,
            "name": entry.name,
            "path": str(entry.path),
            "available": entry.is_available(),
        }
        refusal = self.refusal(entry)
        if refusal is not None:
            base["refusal"] = refusal
        if not base["available"]:
            return base
        activity = self.activity(entry)
        runtime = self._runtimes.get(entry.id)
        if activity is None or runtime is None:
            return {**base, "available": False}
        if time.monotonic() - runtime.slow_at > SUMMARY_TTL_S:
            runtime.slow = _slow_facts(runtime.settings)
            runtime.slow_at = time.monotonic()
        # The badge colour is one small read, so it is never cached: Settings saves it
        # and the very next GET /api/projects (the one the UI asks for after that save) has it.
        return {
            **base,
            **activity,
            **runtime.slow,
            "color": _project_color(runtime.settings),
            "trusted": entry.trusted,
        }


def _slow_facts(settings: Settings) -> dict[str, Any]:
    """Top Next todo, dirty git state, context written: a few reads and git calls, cached."""
    top: dict[str, Any] | None = None
    try:
        board = todo_board(
            settings.meta_dir, settings.state_dir / LOCK_FILE, settings.root, limit=1, done_limit=0
        )
        item = (board["next"] or board["doing"] or [None])[0]
        if item:
            top = {"id": item["id"], "title": item["title"], "priority": item["priority"]}
    except Exception:  # noqa: BLE001 - a broken memory must not break the project list
        top = None
    dirty = any(
        (run_git(directory, "status", "--porcelain") or "").strip()
        for _, directory in repo_dirs(settings.root)
    )
    return {
        "top_todo": top,
        "dirty": dirty,
        "context_written": context_written(settings.meta_dir),
    }


def _project_color(settings: Settings) -> str | None:
    data = tomlfile.read_repo(settings.meta_dir, settings.meta_dir / METADATA_FILE) or {}
    table = data.get("appearance")
    color = table.get("project_color") if isinstance(table, dict) else None
    return color if isinstance(color, str) else None
