"""Session manager: chassis sessions backed by an engine adapter.

A session is also a run: its meta and event log live in the run registry
directory, so the existing Sessions sidebar lists it without changes. The
manager owns the engine conversation, the approval queue and status handling.

Sessions survive a server restart: on construction the manager scans the run
directory and turns every unfinished session into a *restorable* session
(status ``idle``, ``live: false``). Sending a message to it starts a new engine
with ``resume=<engine_session_id>`` and keeps appending to the same run files.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from ..attachments.service import Attachments
from ..connections.catalog import ConnectionCatalog
from ..connections.connection import UnknownConnection
from ..core import logs
from ..engines.base import (
    Engine,
    EngineSession,
)
from ..mcp_http import McpHttpApp
from ..runs.redact import Redactor
from ..runs.registry import RunPinned, RunRegistry, RunRunning
from ..runs.schemas import ChassisEvent, RunSummary
from ..usage.service import UsageService
from .constants import (
    CLOSE_IDLE_S,
    EXTRACTION,
    FINISHED_STATUSES,
    IDLE_STOP_S,
    NO_ENGINE_SESSION_ID,
    PERMISSION_MODES,
    REASONING,
    SHUTDOWN_TIMEOUT_S,
    WORKER,
    lowest_effort,
)
from .errors import (
    ConnectionUnknown,
    EffortNotOffered,
    FirstTurnFailed,
    InvalidRequest,
    ModelNotOffered,
    SessionError,
    SessionNotFound,
    SessionPinned,
    TurnInProgress,
)
from .external_resume import ExternalResume
from .launch import EngineLauncher
from .restore import SessionRestorer
from .schemas import ApprovalInfo
from .session import Session
from .timing import ms_since

log = logs.get("sessions")


class SessionManager:
    """Create, restore and track sessions; the only entry point used by the API."""

    def __init__(
        self,
        *,
        registry: RunRegistry,
        catalog: ConnectionCatalog,
        cwd: Path,
        engine: Engine | None,
        usage: UsageService | None = None,
        meta_dir: Path | None = None,
        mcp: McpHttpApp | None = None,
        mcp_url: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        entry_of: Callable[[], Any] | None = None,
        other_projects: Callable[[], tuple[Path, ...]] | None = None,
        attachments: Attachments | None = None,
    ) -> None:
        self._launcher = EngineLauncher(
            registry=registry,
            catalog=catalog,
            cwd=cwd,
            engine=engine,
            meta_dir=meta_dir,
            mcp=mcp,
            mcp_url=mcp_url,
            entry_of=entry_of,
            other_projects=other_projects,
        )
        self._registry = registry
        self._catalog = catalog
        self._attachments = attachments or Attachments(registry.runs_dir.parent, registry.runs_dir)
        self._cwd = Path(cwd)
        self._mcp = mcp
        self._usage = usage
        self._sessions: dict[str, Session] = {}
        self._clock = clock
        #: The one periodic task that stops idle engines (started with the first live session).
        self._idle_task: asyncio.Task[None] | None = None
        #: Channels: attached by ``app.py`` right after construction.
        self._channels: Any = None
        #: Channels to other projects: attached by the app wiring.
        self._project_channels: Any = None
        #: The end-of-session memory extraction: attached by ``app.py``.
        self._extraction: Any = None
        self._restorer = SessionRestorer(
            registry=registry,
            launcher=self._launcher,
            usage=usage,
            register=self._register_session,
            trusted=lambda: self._trusted(),
            attachments=self._attachments,
        )
        self._external = ExternalResume(
            registry=registry,
            launcher=self._launcher,
            usage=usage,
            adopt=self._adopt,
            new_id=self._new_session_id,
            trusted=lambda: self._trusted(),
            attachments=self._attachments,
        )
        for restored in self._restorer.restore_all():
            self._sessions[restored.id] = restored

    def get(self, session_id: str) -> Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionNotFound(session_id)
        return session

    def maybe_get(self, session_id: str) -> Session | None:
        """Return the managed session or ``None``; never raises."""
        return self._sessions.get(session_id)

    # -- channels and gates -------------------------------------

    @property
    def runs_dir(self) -> Path:
        return self._registry.runs_dir

    @property
    def root(self) -> Path:
        """The project root the manager was created with."""
        return self._cwd

    @property
    def meta_dir(self) -> Path | None:
        """The project's chassis meta folder, when the manager has one."""
        return self._launcher.meta_dir

    def runs_dir_of(self, session_id: str) -> Path | None:
        """Where this project's runs live; the channel events find a closed session's log here."""
        return self._registry.runs_dir

    def attach_channels(self, service: Any) -> None:
        self._channels = service
        self._launcher.channels = service

    def attach_project_channels(self, service: Any) -> None:
        self._project_channels = service
        self._launcher.project_channels = service

    def _channel_services(self) -> tuple[Any, ...]:
        return tuple(
            service for service in (self._channels, self._project_channels) if service is not None
        )

    def attach_gates(self, service: Any) -> None:
        self._launcher.gates = service

    def _trusted(self) -> bool:
        """Whether this project is Trusted: read-only commands skip the card only then."""
        return self._launcher.trusted()

    # -- memory extraction ---------------------------------------

    def attach_extraction(self, service: Any) -> None:
        self._extraction = service

    def is_busy(self, session_id: str) -> bool:
        """Whether a turn or an approval of the session is in flight."""
        session = self._sessions.get(session_id)
        return session is not None and session.is_busy()

    def is_worker(self, session_id: str) -> bool:
        summary = self.maybe_summary(session_id)
        return summary is not None and summary.session_kind == WORKER

    def note_session_end(self, session_id: str, reason: str) -> None:
        """A session ended its work (a report, an idle stop, a close): extract what it learned."""
        if self._extraction is not None:
            self._extraction.request(session_id, reason)

    async def open_headless(self, connection: str, model: str, cwd: Path) -> EngineSession:
        """An engine session for the extraction: no run files, no UI, no tools, not a worker."""
        try:  # the extraction runs at the lowest effort the model offers
            info = self._catalog.info(self._catalog.get(connection))
            effort = lowest_effort(info.efforts.get(model, []))
        except Exception:  # noqa: BLE001 - without effort facts the model keeps its default
            effort = None
        _, _, engine_session = await self._launcher.open(
            connection,
            model=model,
            permission_mode="default",
            cwd=cwd,
            effort=effort,
            kind=EXTRACTION,
            unavailable_hint="the extraction connection is set in Settings > Memory",
        )
        return engine_session

    def start_idle(self) -> None:
        """Start the idle task now (a project that is mounted has idle timers to keep)."""
        self._ensure_idle_task()

    async def stop_idle_task(self) -> None:
        task, self._idle_task = self._idle_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def _check_tools(self, session: Session) -> None:
        """After the first turn: warn once when the agent never listed the chassis tools.

        OpenCode wraps MCP tools in ``execute``, so a model may never call them; the
        memory is then reachable through ``chassis mem`` in the shell.
        """
        if session.tools_checked or self._mcp is None or not session.chassis_tools:
            return
        session.tools_checked = True
        if self._mcp.context(session.id) is None or self._mcp.has_listed(session.id):
            return
        logs.event("sessions", "tools.not_listed", level=logging.WARNING, session=session.id)
        session.append_notice(
            "This agent did not load the chassis tools",
            "Memory works through `chassis mem` and `chassis todo` in the shell.",
        )

    async def _on_session_turn_end(self, session: Session) -> None:
        self._check_tools(session)
        for service in self._channel_services():
            await service.on_turn_end(session)

    def _register_session(self, session: Session) -> None:
        session.clock = self._clock
        session.touch()
        session.add_turn_end_hook(self._on_session_turn_end)

    def live_sessions(self) -> list[Session]:
        return [session for session in self._sessions.values() if session.is_live()]

    # -- idle engines ---------------------------------------------------

    def _ensure_idle_task(self) -> None:
        """Start the idle task in the running loop, once (a task of another loop is replaced)."""
        task = self._idle_task
        if task is not None and not task.done() and task.get_loop() is asyncio.get_running_loop():
            return
        self._idle_task = asyncio.create_task(self._idle_loop(), name="chassis-idle-engines")

    async def _idle_loop(self) -> None:
        while True:
            await asyncio.sleep(IDLE_STOP_S / 10)
            await self.stop_idle()

    async def stop_idle(self) -> None:
        """Stop the engine of every live worker that had nothing to do for ``IDLE_STOP_S``.

        Orchestrators (``reasoning``) keep their engine here; after they sat idle for the extraction
        time their new work goes to the memory extraction. Every session, live or restorable, that
        sat idle past ``CLOSE_IDLE_S`` is then closed (below).

        Nothing in flight (no turn, no approval) and no channel message waiting for it. The session
        stays restorable: the next message, from the user or a channel, resumes it.
        """
        self._extract_idle_orchestrators()
        await self._close_idle_sessions()
        for session in self.live_sessions():
            if session.kind != WORKER or session.is_busy() or session.idle_for() < IDLE_STOP_S:
                continue
            if any(service.store.pending_count(session.id) for service in self._channel_services()):
                continue
            minutes = round(IDLE_STOP_S / 60)
            await session.suspend(f"No activity for {minutes} minutes: send a message to resume.")
            self.note_session_end(session.id, "idle")

    async def _close_idle_sessions(self) -> None:
        """Close the sessions that sat idle past ``CLOSE_IDLE_S`` (12 h reasoning, 30 min worker).

        Idle means the log was not written for that long (the time the sidebar uses to move the
        session to Recenti). A session in a turn, waiting for an approval or with a channel message
        waiting is left alone. It goes through :meth:`close`, like a manual close.
        """
        now = datetime.now().astimezone()
        for session in list(self._sessions.values()):
            limit = CLOSE_IDLE_S.get(session.kind)
            if limit is None or session.status in FINISHED_STATUSES or session.is_busy():
                continue
            last = self._registry.last_active(session.id)
            if last is None or (now - last).total_seconds() < limit:
                continue
            if any(service.store.pending_count(session.id) for service in self._channel_services()):
                continue
            await self.close(session.id)

    def _extract_idle_orchestrators(self) -> None:
        """Orchestrators idle for the extraction time (open or not): extract their new part."""
        limit = self._extraction.idle_seconds() if self._extraction is not None else None
        if limit is None:
            return
        for session in self._sessions.values():
            if session.kind == REASONING and not session.is_busy() and session.idle_for() >= limit:
                self.note_session_end(session.id, "idle")

    def _adopt(self, session: Session, engine_session: EngineSession) -> None:
        """A freshly started session joins the live ones: tools flag, token cleanup, turn hooks."""
        session.chassis_tools = engine_session.mcp_http_used
        if self._mcp is not None:
            session.on_close = self._mcp.forget
        session.set_starter(self._restorer.engine_starter())
        self._sessions[session.id] = session
        self._register_session(session)
        self._ensure_idle_task()

    def maybe_summary(self, session_id: str) -> RunSummary | None:
        try:
            return self._registry.summary(session_id)
        except (ValueError, FileNotFoundError):
            return None

    def list_summaries(self) -> list[RunSummary]:
        try:
            return self._registry.list()
        except OSError:  # pragma: no cover - list() already swallows OSError
            return []

    async def shutdown(self, timeout: float = SHUTDOWN_TIMEOUT_S) -> None:
        """Stop every live engine for a server stop, all at once, within *timeout* seconds.

        A session that is still stopping when the time is up is left to the process teardown.
        """
        if self._idle_task is not None:
            self._idle_task.cancel()
        live = self.live_sessions()
        if not live:
            return
        _, pending = await asyncio.wait(
            [asyncio.ensure_future(session.suspend()) for session in live], timeout=timeout
        )
        for task in pending:
            task.cancel()
        logs.event("sessions", "manager.shutdown", sessions=len(live), unfinished=len(pending))

    async def deliver(self, session_id: str, text: str) -> None:
        """A channel message as a new turn; no user chunk, the channel card shows it."""
        session = self.get(session_id)
        self._ensure_idle_task()
        await session.send(text, source="channel")

    def check_choice(
        self, connection: str | None, model: str | None, effort: str | None
    ) -> tuple[str, str, str | None]:
        """The connection, model and effort a new session starts with.

        The one check a new session and a draft both run: a wrong id is refused with
        the ids the caller can use instead.
        """
        connection, model = self._launcher.fill_choice(connection, model)
        try:
            connection_row = self._catalog.get(connection)
        except UnknownConnection:
            valid = [item.id for item in self._catalog.list() if item.available]
            raise ConnectionUnknown(connection, valid) from None
        models = self._catalog.models(connection)
        # Only what the agent lists now starts a session; the connection's own list
        # still answers when the agent was never asked.
        offered = self._catalog.offered_models(connection)
        choices = offered if offered is not None else models
        chosen_model = model or (choices[0] if choices else "")
        # An alias an older session stored (`opus`) stays valid next to the listed ids.
        if (
            chosen_model
            and choices
            and chosen_model not in choices
            and chosen_model not in self._catalog.model_labels(connection)
        ):
            label = self._catalog.model_labels(connection).get(chosen_model, chosen_model)
            raise ModelNotOffered(connection_row.label, label, offered=list(choices))
        effort = self._launcher.check_effort(connection_row, effort)
        if effort:
            efforts = self._catalog.efforts(connection, chosen_model)
            if efforts and effort not in efforts:
                raise EffortNotOffered(chosen_model, effort, list(efforts))
        return connection, chosen_model, effort

    def connection_choices(self, cwd: Path) -> list[dict[str, Any]]:
        """The connections a session may delegate to: ids, models, efforts and what is refused.

        The same ids ``check_choice`` accepts, so an agent reads them instead of guessing.
        """
        choices: list[dict[str, Any]] = []
        for item in self._catalog.list():
            if not item.available:
                continue
            offered = self._catalog.offered_models(item.id)
            models = offered if offered is not None else self._catalog.models(item.id)
            labels = self._catalog.model_labels(item.id)
            choices.append(
                {
                    "id": item.id,
                    "label": item.label,
                    "default_model": item.default_model,
                    "default_effort": item.default_effort,
                    "models": [
                        {
                            "id": model,
                            "label": labels.get(model, model),
                            "efforts": list(self._catalog.efforts(item.id, model)),
                        }
                        for model in models
                    ],
                    "refused_here": self._launcher.refusal_code(self._catalog.get(item.id), cwd),
                }
            )
        return choices

    async def create(
        self,
        connection: str | None = None,
        model: str | None = None,
        permission_mode: str | None = None,
        title: str | None = None,
        kind: str | None = None,
        effort: str | None = None,
        *,
        cwd: Path | None = None,
        spec: str | None = None,
        hidden: bool = False,
    ) -> RunSummary:
        kind = self._launcher.resolve_kind(kind)
        connection, chosen_model, effort = self.check_choice(connection, model, effort)
        if permission_mode is None:
            # A worker acts on its own in a Trusted project; the rest ask.
            permission_mode = "auto" if kind == WORKER and self._trusted() else "default"
        if permission_mode not in PERMISSION_MODES:
            raise InvalidRequest(f"unknown permission mode: {permission_mode}")
        if permission_mode == "auto" and not self._trusted():
            raise InvalidRequest("auto needs a Trusted project")

        session_cwd = Path(cwd) if cwd is not None else self._cwd
        session_id = self._new_session_id()
        create_started = time.monotonic()
        connection_row, runtime, engine_session = await self._launcher.open(
            connection,
            model=chosen_model,
            permission_mode=permission_mode,
            cwd=session_cwd,
            kind=kind,
            effort=effort,
            session_id=session_id,
            spec=Path(spec) if spec else None,
            unavailable_hint="fix it, or pick another connection in Settings > Connections",
        )
        session = Session(
            session_id=session_id,
            kind=kind,
            hidden=hidden,
            title=title,
            connection=connection_row.id,
            harness=connection_row.harness,
            model=chosen_model,
            permission_mode=permission_mode,
            cwd=session_cwd,
            spec=spec,
            engine=engine_session,
            registry=self._registry,
            redactor=Redactor(runtime.secrets),
            usage=self._usage,
            engine_session_id=engine_session.session_id,
            trusted=lambda: self._trusted(),
            own_roots=self._launcher.session_roots(session_id),
            attachments=self._attachments,
        )
        session.set_timing(
            create_ms=ms_since(create_started),
            spawn_ms=engine_session.spawn_ms,
            session_new_ms=engine_session.session_new_ms,
        )
        if effort:
            session.config_options = {**session.config_options, "effort": effort}
        self._adopt(session, engine_session)
        session.start()
        logs.event(
            "sessions",
            "session.created",
            session=session.id,
            kind=session.kind,
            connection=session.connection,
            model=session.model or None,
            effort=effort or None,
            harness=connection_row.harness,
        )
        logs.event(
            "sessions",
            "session.settings",
            session=session.id,
            level=logs.AI_SUPP,
            connection=session.connection,
            model=session.model or "-",
            effort=effort or "-",
            config_options=session.config_options or None,
            permission_mode=permission_mode,
        )
        return await session.summary()

    async def fork(self, session_id: str) -> RunSummary:
        """Create a new session by forking the parent conversation."""
        parent = self.get(session_id)
        if not parent.engine_session_id:
            raise InvalidRequest("cannot fork: no engine session id")
        caps = parent.capabilities
        if caps is not None and not caps.fork:
            raise InvalidRequest("cannot fork: this agent does not support forking a session")
        session_id = self._new_session_id()
        _row, runtime, engine_session = await self._launcher.open(
            parent.connection,
            model=parent.model,
            permission_mode=parent.permission_mode,
            cwd=Path(parent.cwd),
            resume_session_id=parent.engine_session_id,
            fork_session=True,
            kind=parent.kind,
            effort=(parent.config_options or {}).get("effort"),
            session_id=session_id,
        )
        title = f"{parent.title} (fork)" if parent.title else "fork"
        session = Session(
            session_id=session_id,
            kind=parent.kind,
            spec=parent.spec,
            worktrees=parent.worktrees,
            title=title,
            connection=parent.connection,
            harness=parent.harness,
            model=parent.model,
            permission_mode=parent.permission_mode,
            cwd=parent.cwd,
            engine=engine_session,
            registry=self._registry,
            redactor=Redactor(runtime.secrets),
            parent=parent.id,
            usage=self._usage,
            config_options=parent.config_options,
            trusted=lambda: self._trusted(),
            own_roots=self._launcher.session_roots(session_id),
            attachments=self._attachments,
        )
        self._adopt(session, engine_session)
        session.start()
        return await session.summary()

    async def resume_external(
        self, run_id: str, kind: str | None = None, takeover: bool = False
    ) -> RunSummary:
        """Continue an external Claude Code session as a chassis session."""
        return await self._external.resume(run_id, kind, takeover)

    async def history(
        self, session_id: str, before: int | None, messages: int
    ) -> tuple[list[ChassisEvent], int | None, int]:
        """A page of the conversation that preceded the session."""
        return await self._external.history(session_id, before, messages)

    async def reopen(self, session_id: str, takeover: bool = False) -> RunSummary:
        """Resume a closed or restorable session on its engine session id.

        Same rule as the take-over: never two processes on one session. A live
        external process holding the engine session id blocks the reopen unless
        *takeover* is set. An already attached session is returned unchanged.
        """
        try:
            summary = await asyncio.to_thread(self._registry.summary, session_id)
        except (ValueError, FileNotFoundError):
            raise SessionNotFound(session_id) from None
        if summary.kind != "session":
            raise SessionNotFound(session_id)
        current = self._sessions.get(session_id)
        if current is not None and current.is_live():
            return summary
        if not summary.engine_session_id:
            raise InvalidRequest(NO_ENGINE_SESSION_ID)

        external = self._registry.external
        if external is not None:
            await self._external.release(external, summary.engine_session_id, takeover)

        starter = self._restorer.engine_starter()
        session = self._restorer.session_from_summary(
            summary, status="idle", error=None, starter=starter
        )
        session._engine = await starter(session)
        if current is not None:  # keep followers attached across the swap
            session._subscribers = current._subscribers
        self._sessions[session.id] = session
        self._register_session(session)
        self._ensure_idle_task()
        session.start()
        return await session.summary()

    async def send(self, session_id: str, text: str, attachments: Sequence[str] = ()) -> None:
        session = self.get(session_id)
        # An unknown attachment fails before anything starts or is sent.
        self._attachments.resolve(attachments)
        for service in self._channel_services():
            # A user message is the action the loop guard counts from.
            service.note_user_action(session_id)
        self._ensure_idle_task()
        try:
            await session.send(text, attachments)
        except FirstTurnFailed as exc:
            # The recap names the agent and the model it was asked to start.
            exc.params = self._start_labels(session)
            await self._discard_start(session)
            raise

    def _start_labels(self, session: Session) -> dict[str, str]:
        """The connection's and the model's names as the catalog and the agent give them."""
        try:
            connection = self._catalog.get(session.connection)
        except UnknownConnection:  # a recap never hides the failure it explains
            return {}
        model = self._catalog.model_labels(session.connection).get(
            session.model or "", session.model or ""
        )
        return {"connection": connection.label, "model": model}

    async def _discard_start(self, session: Session) -> None:
        """A new session whose first turn failed is no session: stop the agent, drop its files."""
        await session.close()
        self._sessions.pop(session.id, None)
        with contextlib.suppress(ValueError, FileNotFoundError, RunRunning):
            await asyncio.to_thread(self._registry.delete, session.id)
            await asyncio.to_thread(self._registry.purge, [session.id])
        logs.event("sessions", "session.first_turn_failed", session=session.id)

    async def interrupt(self, session_id: str) -> None:
        await self.get(session_id).interrupt()

    async def set_permission_mode(self, session_id: str, mode: str) -> None:
        if mode not in PERMISSION_MODES:
            raise InvalidRequest(f"unknown permission mode: {mode}")
        if mode == "auto" and not self._trusted():
            raise InvalidRequest("auto needs a Trusted project")
        await self.get(session_id).set_permission_mode(mode)

    async def set_effort(self, session_id: str, effort: str) -> None:
        session = self.get(session_id)
        connection_row = self._catalog.get(session.connection)
        self._launcher.check_effort(connection_row, effort)
        await session.set_effort(effort)

    async def rename(self, session_id: str, title: str) -> RunSummary:
        session = self.get(session_id)
        await session.set_title(title, by_user=True)
        return await session.summary()

    async def resolve_approval(
        self, session_id: str, approval_id: str, decision: str, message: str | None = None
    ) -> None:
        await self.get(session_id).resolve_approval(approval_id, decision, message)

    async def close(self, session_id: str) -> None:
        await self.get(session_id).close()
        for service in self._channel_services():
            await service.session_closed(session_id)
        self.note_session_end(session_id, "closed")

    async def delete(self, session_id: str) -> str:
        """Close the session if it is live, then trash its files (external: hide)."""
        try:
            summary = await asyncio.to_thread(self._registry.summary, session_id)
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None
        if summary.pinned:
            raise SessionPinned(session_id)
        session = self._sessions.get(session_id)
        if session is not None:
            await session.close()
        for service in self._channel_services():
            await service.session_closed(session_id)
        try:
            outcome = await asyncio.to_thread(self._registry.delete, session_id)
        except RunPinned:
            raise SessionPinned(session_id) from None
        except RunRunning:
            raise SessionError(f"still running, stop it first: {session_id}") from None
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None
        self._sessions.pop(session_id, None)
        return outcome

    async def archive(self, session_id: str) -> RunSummary:
        """Move the session to Recenti: an open idle one is closed first; one in a turn
        or waiting for the user is refused."""
        try:
            summary = await asyncio.to_thread(self._registry.summary, session_id)
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None
        if summary.effective_status in ("running", "waiting_approval"):
            raise TurnInProgress(f"in a turn, archive it when it is done: {session_id}")
        if session_id in self._sessions:
            await self.close(session_id)
        try:
            return await asyncio.to_thread(self._registry.update_meta, session_id, archived=True)
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None

    async def set_pinned(self, session_id: str, pinned: bool) -> RunSummary:
        try:
            return await asyncio.to_thread(self._registry.update_meta, session_id, pinned=pinned)
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None

    async def trash(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._registry.list_trash)

    async def restore(self, session_id: str) -> None:
        try:
            await asyncio.to_thread(self._registry.restore, session_id)
        except FileExistsError:
            raise SessionError(f"already exists: {session_id}") from None
        except (FileNotFoundError, ValueError):
            raise SessionNotFound(session_id) from None
        summary = await asyncio.to_thread(self._registry.summary, session_id)
        if (
            summary.kind == "session"
            and summary.status not in FINISHED_STATUSES
            and session_id not in self._sessions
        ):
            self._sessions[session_id] = self._restorer.restore_one(summary)

    async def purge_trash(self, run_ids: list[str]) -> int:
        return await asyncio.to_thread(self._registry.purge, run_ids)

    async def empty_trash(self) -> int:
        return await asyncio.to_thread(self._registry.empty_trash)

    async def snapshot(
        self, session_id: str, count: int = 200
    ) -> tuple[RunSummary, list[ChassisEvent], list[ApprovalInfo]]:
        session = self.get(session_id)
        summary = session.with_auto_review(
            await asyncio.to_thread(self._registry.summary, session_id)
        )
        events, _, _ = await asyncio.to_thread(self._registry.snapshot, session_id, count)
        return summary, events, session.pending_approvals()

    def _new_session_id(self) -> str:
        while True:
            # Local time, aligned with the worker run ids (``YYYYmmdd-HHMMSS-task``).
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            session_id = f"S-{stamp}-{secrets.token_hex(2)}"
            exists = (self._registry.runs_dir / f"{session_id}.meta.json").exists()
            if not exists and session_id not in self._sessions:
                return session_id

    # -- restore --------------------------------------------------------
