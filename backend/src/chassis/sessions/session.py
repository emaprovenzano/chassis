"""One live session: its engine, its turn, its log and its listeners."""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..attachments.schemas import AttachmentInfo
from ..attachments.service import Attachments
from ..core import logs
from ..core.timeutil import now_iso
from ..engines.base import (
    EngineDelta,
    EngineMessage,
    EngineSession,
    PromptAttachment,
    SessionCapabilities,
)
from ..runs.redact import Redactor
from ..runs.registry import RunRegistry
from ..runs.schemas import AgentCommand, Question, QuestionItem, RunSummary, WorktreeRef
from ..usage.service import UsageService
from .approvals import Approvals
from .commands import commands_from_update, parse_commands
from .constants import (
    FIRST_TURN_OUTPUT_UPDATES,
    FIRST_TURN_WAIT_S,
    LAST_TEXT_KEEP,
    MAX_ERROR_CHARS,
    WORKER,
    auto_title,
)
from .errors import (
    EngineStartError,
    FirstTurnFailed,
    InvalidRequest,
    SessionClosed,
    TurnInProgress,
)
from .runlog import RunLog, session_meta
from .schemas import ApprovalInfo
from .timing import TurnTiming, log_turn_end

EngineStarter = Callable[["Session"], Awaitable[EngineSession]]


class Session:
    """One chassis session and its run files.

    A session created from scratch starts with a connected engine. A session
    restored from disk has ``engine=None`` and an ``engine_starter`` used on
    the first message.
    """

    def __init__(
        self,
        *,
        session_id: str,
        title: str | None,
        connection: str,
        harness: str | None = None,
        model: str,
        permission_mode: str,
        cwd: str | Path,
        registry: RunRegistry,
        redactor: Redactor,
        engine: EngineSession | None = None,
        engine_starter: EngineStarter | None = None,
        engine_session_id: str | None = None,
        started_at: datetime | None = None,
        parent: str | None = None,
        status: str = "idle",
        error: str | None = None,
        usage: UsageService | None = None,
        kind: str | None = None,
        spec: str | None = None,
        worktrees: list[WorktreeRef] | None = None,
        hidden: bool = False,
        resumed_from: str | None = None,
        resumed_from_lines: int | None = None,
        config_options: dict[str, str] | None = None,
        done_pending_check: bool = False,
        title_by_user: bool = False,
        available_commands: list[AgentCommand] | None = None,
        question: Question | None = None,
        trusted: Callable[[], bool] = lambda: False,
        own_roots: tuple[Path, ...] = (),
        attachments: Attachments,
    ) -> None:
        self.id = session_id
        self.title = title
        self.title_by_user = title_by_user
        self.connection = connection
        self.harness = harness
        self.model = model
        self.permission_mode = permission_mode
        self.cwd = str(cwd)
        self.started_at = started_at or datetime.now(UTC)
        self.ended_at: datetime | None = None
        self.engine_session_id = engine_session_id
        self.parent = parent
        #: ``reasoning`` or ``worker``.
        self.kind = kind or WORKER
        self.spec = spec
        self.worktrees = list(worktrees or [])
        self.hidden = hidden
        #: A worker sent its final report and waits for the orchestrator to check it.
        self.done_pending_check = done_pending_check
        #: What the agent wrote since its last tool call: the tail of the turn, for the notices.
        self.last_text = ""
        #: How the last turn ended (ACP stopReason, or end_turn) and what the user denied.
        self.last_stop_reason: str | None = None
        self.last_denied: str | None = None
        #: Whether the agent got the chassis tools over MCP HTTP (set by the manager).
        self.chassis_tools = False
        #: The first-turn check that the agent listed the chassis tools ran.
        self.tools_checked = False
        #: Called with the session id when the session closes (the manager revokes its MCP token).
        self.on_close: Callable[[str], None] | None = None
        self.resumed_from = resumed_from
        self.resumed_from_lines = resumed_from_lines
        self.error = error
        self.status = status
        #: ACP session config options chassis set (id -> value), e.g. ``{"effort": "high"}``.
        self.config_options: dict[str, str] = dict(config_options or {})
        #: The agent's own slash commands, as it last advertised them.
        self.available_commands: list[AgentCommand] = list(available_commands or [])
        #: The question waiting for the user's answer, if any.
        self.question: Question | None = question

        self._engine = engine
        self._engine_starter = engine_starter
        self._usage = usage
        self._registry = registry
        self._redactor = redactor
        self._attachments = attachments
        self._runlog = RunLog(registry.runs_dir, session_id, redactor)

        self._turn_running = False
        self._turn_started: datetime | None = None
        #: Turns sent so far, and the first one's outcome: a first turn that fails
        #: before any output means the session was never created.
        self._turns_sent = 0
        self._first_turn_tracked = False
        self._first_turn_saw_output = False
        self._first_turn_error: str | None = None
        self._first_turn_output = asyncio.Event()
        #: A turn ended and the agent may resume by itself (a background subagent reported):
        #: the card's subagents change with that first line, so the summary goes out again
        #:.
        self._after_turn_end = False
        self._closed = False
        #: The manager's clock (monotonic seconds) and when the engine last had something to do.
        self.clock: Callable[[], float] = time.monotonic
        self.last_activity = self.clock()
        self._approvals = Approvals(
            session_id=session_id,
            redactor=redactor,
            append_line=self._append_line,
            broadcast=self._broadcast,
            refresh_status=self._refresh_status,
            is_closed=lambda: self._closed,
            cwd=Path(self.cwd),
            trusted=trusted,
            mode=lambda: self.permission_mode,
            own_roots=own_roots,
            on_denied=self._note_denied,
            reviewed=self._reviewed,
            attachments_root=self._attachments.session_files_dir(session_id),
        )
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        #: One start or restart of the engine at a time: a message waits for a mode change.
        self._engine_lock = asyncio.Lock()
        self._reader: asyncio.Task[None] | None = None
        #: one AI_SUPP line per first turn, so a slow start can be read from the log.
        self._timing = TurnTiming(session_id, "acp", connection)
        #: Called at the end of every turn, in order (the channels listen here).
        self._turn_end_hooks: list[Callable[[Session], Awaitable[None]]] = []

    @property
    def log_path(self) -> Path:
        """The run log this session appends to."""
        return self._runlog.log_path

    # -- turn-end listeners ---------------------------------------------

    @property
    def on_turn_end(self) -> Callable[[Session], Awaitable[None]] | None:
        """The first listener, for the old callers; setting it appends one."""
        return self._turn_end_hooks[0] if self._turn_end_hooks else None

    @on_turn_end.setter
    def on_turn_end(self, hook: Callable[[Session], Awaitable[None]] | None) -> None:
        if hook is not None and hook not in self._turn_end_hooks:
            self._turn_end_hooks.append(hook)

    def add_turn_end_hook(self, hook: Callable[[Session], Awaitable[None]]) -> None:
        if hook not in self._turn_end_hooks:
            self._turn_end_hooks.append(hook)

    def touch(self) -> None:
        """Something happened (a turn, an approval, a message): the idle clock restarts."""
        self.last_activity = self.clock()

    def idle_for(self) -> float:
        return self.clock() - self.last_activity

    def is_busy(self) -> bool:
        """Whether a turn or an approval is in flight (a message must wait for it)."""
        return self._turn_running or bool(self._approvals)

    # -- lifecycle ------------------------------------------------------

    def start(self) -> None:
        """Write the initial run files and start draining engine messages."""
        self._write_meta()
        if self._engine is not None:
            self._attach_engine(self._engine)

    def _attach_engine(self, engine: EngineSession) -> None:
        self._engine = engine
        engine.set_permission_handler(self._approvals.on_permission)
        # ACP engines expose the agent's session id; store it like the Claude engine session id.
        engine_session_id = engine.session_id
        if engine_session_id and engine_session_id != self.engine_session_id:
            self.engine_session_id = engine_session_id
        self.config_options = dict(engine.applied_options)
        commands = parse_commands([dict(row) for row in engine.available_commands])
        if commands:
            # ACP v2 puts the list in the session/new answer; the update replaces it later.
            self.available_commands = commands
        logs.event(
            "sessions",
            "session.settings",
            session=self.id,
            level=logs.AI_SUPP,
            reason="engine attached",
            config_options=self.config_options or None,
        )
        self._reader = asyncio.create_task(self._read_loop())
        self._write_meta()

    async def _ensure_engine(self) -> None:
        """Resume a restorable session on first use."""
        if self._engine is not None:
            return
        if self._engine_starter is None:
            raise SessionClosed(self.id)
        try:
            engine = await self._engine_starter(self)
        except Exception as exc:
            message = self._redactor.text(str(exc) or exc.__class__.__name__)
            self.error = message[:MAX_ERROR_CHARS]
            self.ended_at = datetime.now(UTC)
            self.status = "error"
            self._write_meta()
            raise EngineStartError(self.error) from exc
        self._attach_engine(engine)
        await self._broadcast_summary()

    async def close(self) -> None:
        """Stop the engine, reject pending approvals and mark the run done."""
        if self._closed:
            return
        self._closed = True
        self._approvals.reject_all("session closed")
        engine = self._engine
        if engine is not None:
            with contextlib.suppress(Exception):
                await engine.close()
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader
            self._reader = None
        self.ended_at = datetime.now(UTC)
        if self.question is not None:
            self.question = None
            self._write_meta()
        if self.on_close is not None:
            self.on_close(self.id)
        logs.event(
            "sessions",
            "session.closed",
            session=self.id,
            kind=self.kind,
            status=self.status,
            connection=self.connection,
        )
        await self._refresh_status()

    def set_starter(self, starter: EngineStarter) -> None:
        """How to start the engine again after :meth:`suspend` (a restored session has one)."""
        self._engine_starter = starter

    async def suspend(self, reason: str | None = None, *, announce: bool = True) -> None:
        """Stop the engine (server stop, or *reason*: it sat idle); the session is not closed.

        *announce* is off when a new engine follows at once: the UI would show the session closed.
        It stays restorable (``idle``, ``live: false``) and, when a turn or an approval was in
        flight, it is marked ``interrupted`` so the UI can say so. The log is already on disk.
        """
        if self._closed or self._engine is None:
            return
        interrupted = self.is_busy()
        self._approvals.reject_all("server stopping")
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader
            self._reader = None
        engine, self._engine = self._engine, None
        if interrupted:
            # A turn in flight keeps the agent busy after the deny: without this the engine waits
            # for it to end (Claude Code: 5 s of grace after stdin EOF) and the stop times out.
            with contextlib.suppress(Exception):
                await asyncio.wait_for(engine.interrupt(), 1.0)
        with contextlib.suppress(Exception):
            await engine.close()
        self._turn_running = False
        self.status = "idle"
        if self.on_close is not None:
            self.on_close(self.id)
        if reason is not None:
            self.append_notice("Engine stopped", reason, severity="info")
        self._write_meta()
        if interrupted:
            self._registry.update_meta(self.id, interrupted=True)
        logs.event(
            "sessions",
            "session.suspended",
            session=self.id,
            interrupted=interrupted,
            reason=reason or "server stopping",
        )
        if announce:
            await self._broadcast_summary()

    async def summary(self) -> RunSummary:
        return self.with_auto_review(await asyncio.to_thread(self._registry.summary, self.id))

    def with_auto_review(self, summary: RunSummary) -> RunSummary:
        """The summary with the live engine's reviewer state for the UI."""
        return summary.model_copy(update={"auto_review": self._reviewed()})

    def is_live(self) -> bool:
        """Whether an engine is currently attached to this session."""
        return self._engine is not None and not self._closed and self.error is None

    @property
    def capabilities(self) -> SessionCapabilities | None:
        """What the attached agent advertised, or ``None`` while no engine is attached."""
        return self._engine.capabilities if self._engine is not None else None

    # -- turn control ---------------------------------------------------

    async def send(
        self, text: str, attachments: Sequence[str] = (), *, source: str = "user"
    ) -> None:
        self._require_open()
        if self._turn_running:
            raise TurnInProgress(self.id)
        # Reserved before any await: a second send racing this one is refused at once.
        self._turn_running = True
        self.touch()  # before the engine starts: the idle task must not stop it half-resumed
        try:
            async with self._engine_lock:
                await self._ensure_engine()
            engine = self._engine
            if engine is None:  # pragma: no cover - guarded by _ensure_engine
                raise SessionClosed(self.id)
            infos = await asyncio.to_thread(self._attachments.resolve, list(attachments))
            linked = (
                await asyncio.to_thread(self._attachments.link, self.id, infos) if infos else []
            )
        except BaseException:
            # Nothing was sent: free the turn and put the status back as it was.
            self._turn_running = False
            with contextlib.suppress(BaseException):
                await self._refresh_status()
            raise
        self._turn_started = datetime.now(UTC)
        self._turns_sent += 1
        # Only a session with no history at all: a restored one that fails keeps its thread.
        first_turn = self._turns_sent == 1 and self._runlog.initial_lines == 0
        self._first_turn_tracked = first_turn
        self.last_text = ""
        self.last_stop_reason = None
        self.last_denied = None
        self.done_pending_check = False  # a new message puts a checked worker back to work
        self._timing.note_sent()
        logs.event("sessions", "turn.start", session=self.id)
        logs.event(
            "sessions",
            "message.sent",
            session=self.id,
            chars=len(text),
            files=len(infos) or None,
            source=source,
        )
        self._append_turn_model()
        if source != "channel":
            self._append_user_message(text, infos)
        title_source = text if text.strip() else (infos[0].name if infos else "")
        if source != "channel" and not self.title and (title := auto_title(title_source)):
            await self.set_title(title)
        await self._refresh_status()
        prompt_attachments = [
            PromptAttachment(path=item.path, mime=item.info.mime, size=item.info.size)
            for item in linked
        ]
        try:
            await engine.send(text, prompt_attachments)
        except Exception as exc:
            await self._fail(str(exc) or exc.__class__.__name__)
            raise
        if source == "user":
            await self._clear_question()
        if first_turn:
            await self._settle_first_turn()
        if infos:
            await asyncio.to_thread(self._attachments.discard, [info.id for info in infos])

    async def _settle_first_turn(self) -> None:
        """Hold the first message until the turn shows something, ends, or the wait is over.

        A start the agent refuses (no balance, an expired login) is answered at once: the caller
        gets the agent's own message and the session is thrown away.
        """
        try:
            async with asyncio.timeout(FIRST_TURN_WAIT_S):
                await self._first_turn_output.wait()
        except TimeoutError:
            return
        if self._first_turn_error is not None:
            raise FirstTurnFailed(self._first_turn_error)

    def _note_first_turn(self, payload: dict[str, Any]) -> None:
        """Track whether the first turn worked at all, and the error it ended on."""
        if not self._first_turn_tracked or self._first_turn_error is not None:
            return
        kind = payload.get("type")
        update = payload.get("update")
        if kind == "update" and isinstance(update, dict):
            if update.get("sessionUpdate") in FIRST_TURN_OUTPUT_UPDATES:
                self._note_first_turn_output()
            return
        if kind == "permission_request":
            self._note_first_turn_output()
            return
        if kind in ("assistant", "user", "stream_event"):
            # The pre-ACP Claude lines the tests and old logs use: the agent produced something.
            self._note_first_turn_output()
            return
        if kind not in ("result", "turn_end"):
            return
        error = turn_error_text(payload)
        if error is not None and not self._first_turn_saw_output:
            self._first_turn_error = error
        self._first_turn_output.set()

    def _note_first_turn_output(self) -> None:
        if self._first_turn_tracked:
            self._first_turn_saw_output = True
            self._first_turn_output.set()

    async def interrupt(self) -> None:
        self._require_open()
        if self._engine is None:
            raise InvalidRequest("session is not running")
        # A permission request in flight belongs to the cancelled turn: drop it, or the UI would
        # keep a card no engine can answer.
        self._approvals.reject_all("cancelled")
        await self._engine.interrupt()
        await self._refresh_status()

    async def set_permission_mode(self, mode: str) -> None:
        self._require_open()
        engine = self._engine
        if engine is not None and engine.mode_at_start and mode != self.permission_mode:
            async with self._engine_lock:
                if self.is_busy():
                    raise TurnInProgress(self.id)
                self.permission_mode = mode
                self._write_meta()
                await self._restart_engine()
            return
        self.permission_mode = mode
        self._write_meta()
        if engine is not None:
            await engine.set_permission_mode(mode)
        await self._broadcast_summary()

    async def _restart_engine(self) -> None:
        """Resume the conversation in a new process, which reads the new policy at its start.

        The session stays open for the UI. When the new process does not start, it is left
        suspended: the user resumes it from the chat.
        """
        await self.suspend(announce=False)
        try:
            if self._engine_starter is not None:
                engine = await self._engine_starter(self)
                if self._closed:
                    await engine.close()
                    return
                self._attach_engine(engine)
        except Exception as exc:
            logs.event(
                "sessions", "session.restart_failed", session=self.id, error=exc.__class__.__name__
            )
        await self._broadcast_summary()

    async def set_effort(self, effort: str) -> None:
        """Change the reasoning effort of the open session, as ``/effort`` does.

        The engine sets it through the agent's own ``effort`` config option. A session whose engine
        is stopped (idle, or restored after a restart) is not started for this: starting an agent
        takes seconds and the value is only kept, then applied by the start the next message makes.
        """
        self._require_open()
        if self.is_busy():
            raise TurnInProgress(self.id)
        engine = self._engine
        if engine is not None:
            try:
                await engine.set_effort(effort)
            except Exception as exc:
                raise InvalidRequest(self._redactor.text(str(exc) or "effort not applied")) from exc
        self.config_options = {**self.config_options, "effort": effort}
        self._write_meta()
        await self._broadcast_summary()

    async def set_title(self, title: str, *, by_user: bool = False) -> None:
        self.title = title
        self.title_by_user = by_user
        self._write_meta()
        await self._broadcast_summary()

    async def ask_question(self, questions: list[QuestionItem]) -> Question:
        """Record the agent's question in this session (a second call replaces it)."""
        question = Question(
            id=f"q-{secrets.token_hex(4)}",
            asked_at=datetime.now(UTC),
            questions=questions,
        )
        self.question = question
        self._write_meta()
        logs.event("sessions", "question.asked", session=self.id, questions=len(questions))
        await self._broadcast_summary()
        return question

    async def _clear_question(self) -> None:
        question, self.question = self.question, None
        if question is None:
            return
        self._write_meta()
        logs.event(
            "sessions", "question.answered", session=self.id, questions=len(question.questions)
        )
        await self._broadcast_summary()

    def _require_open(self) -> None:
        if self._closed or self.error is not None:
            raise SessionClosed(self.id)

    # -- approvals ------------------------------------------------------

    def _reviewed(self) -> bool:
        """Whether the attached engine is currently in its reviewer mode (read every request)."""
        engine = self._engine
        return bool(engine is not None and engine.reviewed)

    def _note_denied(self, reference: str) -> None:
        self.last_denied = reference

    def pending_approvals(self) -> list[ApprovalInfo]:
        """Return pending approvals with secrets already masked."""
        return self._approvals.pending()

    async def resolve_approval(self, approval_id: str, decision: str, message: str | None) -> None:
        self.touch()
        await self._approvals.resolve(approval_id, decision, message)

    # -- subscriptions --------------------------------------------------

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    def _broadcast(self, message: dict[str, Any]) -> None:
        safe = self._redactor.value(message)
        for queue in list(self._subscribers):
            queue.put_nowait(safe)

    # -- engine message pump -------------------------------------------

    async def _read_loop(self) -> None:
        engine = self._engine
        if engine is None:  # pragma: no cover - only started with an engine
            return
        try:
            async for item in engine:
                if isinstance(item, EngineDelta):
                    self._timing.note_first(text=True)
                    self._note_first_turn_output()
                    self._broadcast({"type": "delta", "text": item.text})
                elif isinstance(item, EngineMessage):
                    self._timing.note_first(text=False)
                    await self._handle_message(item.data)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._fail(str(exc) or exc.__class__.__name__)

    async def _handle_message(self, payload: dict[str, Any]) -> None:
        if payload.get("type") == "rate_limit":
            # Account-wide subscription limits; kept in memory, not in the log.
            if self._usage is not None:
                self._usage.record_rate_limit(self.connection, payload)
            return
        self._append_line(payload)
        self._note_text(payload)
        self._note_first_turn(payload)
        engine_session_id = engine_session_id_of(payload)
        if engine_session_id and engine_session_id != self.engine_session_id:
            self.engine_session_id = engine_session_id
            self._write_meta()
        update = payload.get("update")
        commands = commands_from_update(update) if isinstance(update, dict) else None
        if commands is not None:
            # One list, replaced whole: the agent's own commands change with its skills.
            self.available_commands = commands
            self._write_meta()
            await self._broadcast_summary()
        if payload.get("type") in ("result", "turn_end"):
            turn = payload.get("turn")
            reason = turn.get("stopReason") if isinstance(turn, dict) else None
            self.last_stop_reason = reason if isinstance(reason, str) and reason else "end_turn"
            self._turn_running = False
            self.touch()
            self._timing.log()
            log_turn_end(self.id, payload, self._turn_started)
            self._turn_started = None
        if isinstance(update, dict) and update.get("sessionUpdate") in (
            "current_mode_update",
            "config_option_update",
        ):
            await self._broadcast_summary()
        await self._refresh_status()
        await self._refresh_subagents(payload)
        if payload.get("type") in ("result", "turn_end"):
            for hook in list(self._turn_end_hooks):
                await hook(self)

    async def _refresh_subagents(self, payload: dict[str, Any]) -> None:
        """Broadcast the summary when the subagents may have changed.

        A subagent starts and ends on a tool call; OpenCode's child ends when the parent goes on
        after a turn end, which is the first line after it. A status change already broadcasts a
        summary: this covers the run that keeps going with no new turn end.
        """
        if payload.get("type") in ("result", "turn_end"):
            self._after_turn_end = True
            return
        update = payload.get("update")
        session_update = update.get("sessionUpdate") if isinstance(update, dict) else None
        tool_line = session_update in ("tool_call", "tool_call_update")
        resumed = self._after_turn_end
        self._after_turn_end = False
        if tool_line or resumed:
            await self._broadcast_summary()

    def _note_text(self, payload: dict[str, Any]) -> None:
        """Keep the agent's text since its last tool call (the end of a turn, if it speaks last)."""
        update = payload.get("update")
        if not isinstance(update, dict):
            return
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            content = update.get("content")
            text = content.get("text") if isinstance(content, dict) else None
            if isinstance(text, str):
                self.last_text = (self.last_text + text)[-LAST_TEXT_KEEP:]
        elif kind in ("tool_call", "tool_call_update"):
            self.last_text = ""

    async def mark_done_pending_check(self) -> None:
        """The worker sent its final report: its status says it waits for the check."""
        self.done_pending_check = True
        self._write_meta()
        await self._broadcast_summary()

    def set_timing(
        self,
        *,
        create_ms: int | None,
        spawn_ms: int | None,
        session_new_ms: int | None,
    ) -> None:
        """The numbers of this start, logged once at the first turn."""
        self._timing.set_start(
            create_ms=create_ms, spawn_ms=spawn_ms, session_new_ms=session_new_ms
        )

    async def _fail(self, message: str) -> None:
        if self.status == "error" or self._closed:
            return
        self.error = self._redactor.text(message)[:MAX_ERROR_CHARS]
        self._turn_running = False
        if self._first_turn_tracked and not self._first_turn_saw_output:
            self._first_turn_error = self.error
        self._first_turn_output.set()
        if self.on_close is not None:
            self.on_close(self.id)
        self._approvals.reject_all("session failed")
        engine = self._engine
        if engine is not None:
            with contextlib.suppress(Exception):
                await engine.close()
        self.ended_at = datetime.now(UTC)
        await self._refresh_status()

    # -- run files and status ------------------------------------------

    def _append_turn_model(self) -> None:
        """The model this turn runs on, as an ``init`` event ahead of it.

        The thread reads the model of a turn from the latest ``init`` event (``groupTurns``), so
        a model switch shows on the turn where it happens; Claude's own stream-json logs carry
        the same event (``translate_claude``).
        """
        if self.model:
            self._append_line(
                {
                    "source": "acp",
                    "ts": now_iso(),
                    "type": "init",
                    "init": {"model": self.model},
                }
            )

    def _append_user_message(self, text: str, attachments: Sequence[AttachmentInfo] = ()) -> None:
        update: dict[str, Any] = {
            "sessionUpdate": "user_message_chunk",
            "content": {"type": "text", "text": text},
        }
        if attachments:
            update["attachments"] = [info.model_dump() for info in attachments]
        self._append_line(
            {
                "source": "acp",
                "ts": now_iso(),
                "type": "update",
                "update": update,
            }
        )

    def append_event(self, payload: dict[str, Any]) -> None:
        """Append one already-shaped event to the run log (channels).

        The line is always a chassis event envelope (``source: "acp"``): that is what makes
        ``read_line`` hand it back as it is.
        """
        self.touch()
        self._append_line({**payload, "source": "acp"})

    def append_notice(self, title: str, description: str, severity: str = "warning") -> None:
        """A notice in the thread."""
        self._append_line(
            {
                "source": "acp",
                "ts": now_iso(),
                "type": "update",
                "update": {
                    "sessionUpdate": "notice",
                    "severity": severity,
                    "title": title,
                    "description": description,
                },
            }
        )

    def _append_line(self, payload: dict[str, Any]) -> None:
        events = self._runlog.append(payload)
        if events:
            self._broadcast({"type": "events", "events": events})

    def _desired_status(self) -> str:
        if self._closed:
            return "done"
        if self.status == "error" or self.error is not None:
            return "error"
        if self._approvals:
            return "waiting_approval"
        if self._turn_running:
            return "running"
        return "idle"

    async def _refresh_status(self) -> None:
        status = self._desired_status()
        if status == self.status:
            return
        logs.event(
            "sessions",
            "session.status",
            session=self.id,
            level=logs.AI_SUPP,
            old=self.status,
            new=status,
        )
        self.status = status
        self._write_meta()
        await self._broadcast_summary()

    async def _broadcast_summary(self) -> None:
        try:
            summary = await asyncio.to_thread(self._registry.summary, self.id)
        except (ValueError, FileNotFoundError):
            return
        safe = self.with_auto_review(summary)
        self._broadcast({"type": "summary", "summary": safe.model_dump(mode="json")})

    def _write_meta(self) -> None:
        self._runlog.write_meta(session_meta(self))


def engine_session_id_of(payload: dict[str, Any]) -> str | None:
    value = payload.get("session_id")
    return value if isinstance(value, str) and value else None


def turn_error_text(payload: dict[str, Any]) -> str | None:
    """The agent's own message for a turn that ended in an error, else a plain one."""
    if payload.get("type") == "result":
        if payload.get("is_error") is not True:
            return None
        text = payload.get("result")
        return text if isinstance(text, str) and text.strip() else "the agent failed the turn"
    turn = payload.get("turn")
    if not isinstance(turn, dict) or turn.get("is_error") is not True:
        return None
    text = turn.get("text")
    if isinstance(text, str) and text.strip():
        return text
    reason = turn.get("stopReason")
    return (
        f"the agent stopped the turn: {reason}"
        if isinstance(reason, str)
        else "the agent failed the turn"
    )
