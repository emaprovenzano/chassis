"""Resuming a session opened outside chassis."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from ..attachments.service import Attachments
from ..external import live
from ..runs.redact import Redactor
from ..runs.registry import RunRegistry
from ..runs.schemas import ChassisEvent, RunSummary
from ..usage.service import UsageService
from .constants import (
    REASONING,
    TAKEOVER_POLL_S,
    TAKEOVER_TIMEOUT_S,
)
from .errors import (
    ExternalSessionLive,
    ExternalSessionStillRunning,
    InvalidRequest,
    SessionNotFound,
)
from .launch import EngineLauncher
from .session import Session


class ExternalResume:
    """Continues a Claude Code session opened outside chassis, as a chassis session."""

    def __init__(
        self,
        *,
        registry: RunRegistry,
        launcher: EngineLauncher,
        usage: UsageService | None,
        adopt: Callable[[Session, Any], None],
        new_id: Callable[[], str],
        trusted: Callable[[], bool] = lambda: False,
        attachments: Attachments | None = None,
    ) -> None:
        self._registry = registry
        self._launcher = launcher
        self._usage = usage
        self._adopt = adopt
        self._new_id = new_id
        self._trusted = trusted
        self._attachments = attachments or Attachments(registry.runs_dir.parent, registry.runs_dir)

    async def resume(
        self, run_id: str, kind: str | None = None, takeover: bool = False
    ) -> RunSummary:
        """Continue an external Claude Code session as a chassis session.

        Never two processes on one session: a live external process blocks the
        resume unless *takeover* is set, in which case it gets SIGTERM and we
        wait for it to exit (SIGKILL is never used).
        """
        external = self._registry.external
        if external is None or not external.is_external(run_id):
            raise SessionNotFound(run_id)
        kind = self._launcher.resolve_kind(kind or REASONING)
        try:
            source = await asyncio.to_thread(external.summary, run_id)
        except (ValueError, FileNotFoundError):
            raise SessionNotFound(run_id) from None
        if source.resumed_as is not None:
            raise InvalidRequest(f"already resumed as {source.resumed_as}")
        engine_session_id = external.session_id(run_id)

        await self.release(external, run_id, takeover)
        earlier_lines = await asyncio.to_thread(external.line_count, run_id)

        connection, model = self._launcher.resume_target(source.connection, source.model)
        session_id = self._new_id()
        row, runtime, engine_session = await self._launcher.open(
            connection,
            model=model,
            permission_mode="default",
            cwd=self._launcher.cwd,
            resume_session_id=engine_session_id,
            kind=kind,
            session_id=session_id,
        )
        session = Session(
            session_id=session_id,
            kind=kind,
            title=source.title,
            connection=row.id,
            harness=row.harness,
            model=model,
            permission_mode="default",
            cwd=self._launcher.cwd,
            engine=engine_session,
            registry=self._registry,
            redactor=Redactor(runtime.secrets),
            engine_session_id=engine_session_id,
            usage=self._usage,
            resumed_from=run_id,
            resumed_from_lines=earlier_lines,
            trusted=self._trusted,
            own_roots=self._launcher.session_roots(session_id),
            attachments=self._attachments,
        )
        self._adopt(session, engine_session)
        session.start()
        return await session.summary()

    async def release(self, external: Any, run_id: str, takeover: bool) -> None:
        entry = await asyncio.to_thread(external.live_session, run_id)
        if entry is None:
            if await asyncio.to_thread(external.is_live, run_id):
                raise ExternalSessionLive(None, None)  # registry unusable, file is hot
            return
        if not takeover:
            raise ExternalSessionLive(entry.pid, entry.kind)
        if not external.can_signal(entry):
            raise ExternalSessionLive(entry.pid, entry.kind)
        refusal = live.takeover_refusal(entry.pid)
        if refusal is not None:
            raise InvalidRequest(refusal)
        try:
            await asyncio.to_thread(live.terminate, entry.pid)
        except ProcessLookupError:
            return
        except OSError:
            raise ExternalSessionStillRunning(entry.pid, entry.kind) from None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + TAKEOVER_TIMEOUT_S
        while loop.time() < deadline:
            current = await asyncio.to_thread(external.live_session, run_id)
            if current is None or current.pid != entry.pid:
                return
            await asyncio.sleep(TAKEOVER_POLL_S)
        raise ExternalSessionStillRunning(entry.pid, entry.kind)

    async def history(
        self, session_id: str, before: int | None, messages: int
    ) -> tuple[list[ChassisEvent], int | None, int]:
        """A page of the conversation that preceded the session."""
        try:
            summary = await asyncio.to_thread(self._registry.summary, session_id)
        except (ValueError, FileNotFoundError):
            raise SessionNotFound(session_id) from None
        if summary.kind != "session":
            raise SessionNotFound(session_id)
        external = self._registry.external
        source = summary.resumed_from
        if external is None or not source or not external.is_external(source):
            return [], None, 0
        try:
            return await asyncio.to_thread(
                lambda: external.history(
                    source,
                    lines=summary.resumed_from_lines,
                    before=before,
                    messages=messages,
                )
            )
        except (ValueError, FileNotFoundError):
            return [], None, 0
