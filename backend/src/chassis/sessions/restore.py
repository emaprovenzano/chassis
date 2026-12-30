"""Bringing sessions back from their run files."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path
from typing import cast

from ..attachments.service import Attachments
from ..connections.connection import (
    Connection,
    ConnectionUnavailable,
    UnknownConnection,
)
from ..engines.base import (
    EngineSession,
)
from ..runs.redact import Redactor
from ..runs.registry import RunRegistry
from ..runs.schemas import RunSummary, session_kind_of
from ..usage.service import UsageService
from .constants import (
    FINISHED_STATUSES,
    INTERRUPTED_STATUSES,
    NO_ENGINE_SESSION_ID,
    PERMISSION_MODES,
)
from .errors import (
    EngineStartError,
)
from .launch import EngineLauncher
from .session import EngineStarter, Session


class SessionRestorer:
    """Turns sessions on disk back into live ones (at start, on reopen, after a trash restore)."""

    def __init__(
        self,
        *,
        registry: RunRegistry,
        launcher: EngineLauncher,
        usage: UsageService | None,
        register: Callable[[Session], None],
        trusted: Callable[[], bool] = lambda: False,
        attachments: Attachments | None = None,
    ) -> None:
        self._registry = registry
        self._launcher = launcher
        self._usage = usage
        self._register = register
        self._trusted = trusted
        self._attachments = attachments or Attachments(registry.runs_dir.parent, registry.runs_dir)

    def restore_all(self) -> list[Session]:
        """Turn unfinished sessions on disk into restorable in-memory sessions."""
        try:
            summaries = self._registry.list()
        except OSError:  # pragma: no cover - list() already swallows OSError
            return []
        return [
            self.restore_one(summary)
            for summary in summaries
            if summary.kind == "session" and summary.status not in FINISHED_STATUSES
        ]

    def restore_one(self, summary: RunSummary) -> Session:
        status = "idle"
        error = None
        secrets: tuple[str, ...] = ()
        starter: EngineStarter | None = None

        try:
            found = self._launcher.catalog.get(summary.connection)
        except UnknownConnection:
            found = None
            status = "error"
            error = f"cannot resume: unknown connection {summary.connection}"
        else:
            # The key may be back by the time the user sends a message.
            with contextlib.suppress(ConnectionUnavailable):
                secrets = self._launcher.catalog.runtime(cast(Connection, found)).secrets

        if summary.engine_session_id is None:
            status = "error"
            error = NO_ENGINE_SESSION_ID
        elif status != "error":
            starter = self.engine_starter()

        session = self.session_from_summary(
            summary, status=status, error=error, secrets=secrets, starter=starter
        )
        # A status still "running" on disk means the server stopped in the middle of a turn. The
        # flag stays through further restarts and ends when the session is resumed (its meta is
        # then written from the live session).
        interrupted = summary.status in INTERRUPTED_STATUSES or bool(summary.interrupted)
        self._registry.update_meta(
            session.id,
            status=session.status,
            error=session.error,
            live=False,
            interrupted=interrupted or None,
        )
        return session

    def session_from_summary(
        self,
        summary: RunSummary,
        *,
        status: str,
        error: str | None,
        secrets: tuple[str, ...] | None = None,
        starter: EngineStarter | None = None,
    ) -> Session:
        if secrets is None:
            secrets = ()
            with contextlib.suppress(UnknownConnection, ConnectionUnavailable):
                catalog = self._launcher.catalog
                secrets = catalog.runtime(catalog.get(summary.connection)).secrets
        permission_mode = summary.permission_mode or "default"
        if permission_mode not in PERMISSION_MODES or (
            permission_mode == "auto" and not self._trusted()
        ):
            permission_mode = "default"
            with contextlib.suppress(FileNotFoundError):
                self._registry.update_meta(summary.run_id, permission_mode=permission_mode)
        session = Session(
            session_id=summary.run_id,
            title=summary.title,
            connection=summary.connection,
            harness=summary.harness,
            model=summary.model,
            permission_mode=permission_mode,
            cwd=summary.cwd,
            registry=self._registry,
            redactor=Redactor(secrets),
            engine_starter=starter,
            engine_session_id=summary.engine_session_id,
            started_at=summary.started_at,
            parent=summary.parent,
            status=status,
            error=error,
            usage=self._usage,
            kind=session_kind_of(summary),
            spec=summary.spec,
            worktrees=summary.worktrees,
            hidden=bool(summary.hidden),
            resumed_from=summary.resumed_from,
            resumed_from_lines=summary.resumed_from_lines,
            config_options=summary.config_options,
            done_pending_check=bool(summary.done_pending_check),
            title_by_user=bool(summary.title_by_user),
            available_commands=summary.available_commands,
            question=summary.question,
            trusted=self._trusted,
            own_roots=self._launcher.session_roots(summary.run_id),
            attachments=self._attachments,
        )
        self._register(session)
        return session

    def engine_starter(self) -> EngineStarter:
        async def start(session: Session) -> EngineSession:
            _row, _runtime, engine_session = await self._launcher.open(
                session.connection,
                model=session.model,
                permission_mode=session.permission_mode,
                cwd=Path(session.cwd),
                resume_session_id=session.engine_session_id,
                kind=session.kind,
                effort=(session.config_options or {}).get("effort"),
                session_id=session.id,
                error=EngineStartError,
            )
            # A resumed session gets a fresh token, never the one from before the restart.
            session.chassis_tools = engine_session.mcp_http_used
            session.on_close = self._launcher.mcp.forget if self._launcher.mcp is not None else None
            return engine_session

        return start
