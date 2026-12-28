"""The manager behind the cross-project channel service: finds the project of a session."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

from ..core.config import ProjectContext, Settings
from ..sessions.constants import FINISHED_STATUSES, REASONING
from ..sessions.errors import SessionNotFound
from .errors import ProjectNotFound
from .repository import ProjectEntry

log = logging.getLogger("chassis.projects.leads")


class ProjectLeads:
    """The manager of ``ProjectChannelService``: forwards each session id to its project."""

    def __init__(self, hub: Any) -> None:
        self._hub = hub

    def _entries(self) -> list[ProjectEntry]:
        try:
            return list(self._hub.registry.list())
        except Exception:  # noqa: BLE001 - a broken registry must not break the channels
            log.exception("project registry unreadable for leads")
            return []

    def _runtime_for(self, session_id: str) -> Any:
        for runtime in self._hub.runtimes():
            manager = getattr(runtime.app.state, "session_manager", None)
            if manager is not None and (
                manager.maybe_get(session_id) is not None
                or manager.maybe_summary(session_id) is not None
            ):
                return runtime
        for entry in self._entries():
            if not entry.is_available():
                continue
            try:
                settings = Settings.of(self._hub.app_settings, ProjectContext(entry.path))
                meta = Path(settings.state_dir) / "runs" / f"{session_id}.meta.json"
            except Exception:  # noqa: BLE001 - a broken folder is skipped
                continue
            if not meta.exists():
                continue
            try:
                runtime = self._hub.runtime(entry.id)
            except Exception:  # noqa: BLE001 - a project that fails to build is skipped
                log.exception("project %s not built for session %s", entry.id, session_id)
                continue
            manager = getattr(runtime.app.state, "session_manager", None)
            if manager is not None and (
                manager.maybe_get(session_id) is not None
                or manager.maybe_summary(session_id) is not None
            ):
                return runtime
        return None

    def maybe_get(self, session_id: str) -> Any:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            return None
        return runtime.app.state.session_manager.maybe_get(session_id)

    def maybe_summary(self, session_id: str) -> Any:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            return None
        return runtime.app.state.session_manager.maybe_summary(session_id)

    async def deliver(self, session_id: str, text: str) -> None:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            raise SessionNotFound(session_id)
        await self._hub.ensure_started(runtime)
        manager = runtime.app.state.session_manager
        if manager.maybe_get(session_id) is None:
            raise SessionNotFound(session_id)
        await manager.deliver(session_id, text)

    async def interrupt(self, session_id: str) -> None:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            raise SessionNotFound(session_id)
        await runtime.app.state.session_manager.interrupt(session_id)

    def live_sessions(self) -> list[Any]:
        return [
            session
            for runtime in self._hub.runtimes()
            for session in runtime.app.state.session_manager.live_sessions()
        ]

    def list_summaries(self) -> list[Any]:
        return [
            summary
            for runtime in self._hub.runtimes()
            for summary in runtime.app.state.session_manager.list_summaries()
        ]

    def project_of(self, session_id: str) -> ProjectEntry | None:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            return None
        try:
            return cast(ProjectEntry, self._hub.registry.get(runtime.entry.id))
        except ProjectNotFound:
            return None

    def leads(self, excluding: str) -> list[dict[str, Any]]:
        """The other available and trusted projects and their open leads."""
        rows: list[dict[str, Any]] = []
        for entry in self._entries():
            if entry.id == excluding or not entry.is_available() or not entry.trusted:
                continue
            try:
                runtime = self._hub.runtime(entry.id)
                manager = runtime.app.state.session_manager
                summaries = manager.list_summaries()
            except Exception:  # noqa: BLE001 - a project that fails to build is skipped
                log.exception("project %s not built for leads", entry.id)
                continue
            found: list[dict[str, Any]] = []
            for summary in summaries:
                if (
                    summary.kind != "session"
                    or summary.session_kind != REASONING
                    or summary.hidden
                    or summary.effective_status in FINISHED_STATUSES
                ):
                    continue
                live = manager.maybe_get(summary.run_id)
                busy = bool(live.is_busy()) if live is not None else False
                title = (
                    (live.title if live is not None and live.title else summary.title)
                    or summary.task
                    or summary.run_id
                )
                found.append(
                    {
                        "project": entry.id,
                        "project_name": entry.name,
                        "session": summary.run_id,
                        "title": title,
                        "busy": busy,
                    }
                )
            if found:
                rows.extend(found)
            else:
                rows.append(
                    {
                        "project": entry.id,
                        "project_name": entry.name,
                        "session": None,
                        "title": None,
                        "busy": None,
                    }
                )
        return rows

    def runs_dir_of(self, session_id: str) -> Path | None:
        runtime = self._runtime_for(session_id)
        if runtime is None:
            return None
        return cast(Path, runtime.app.state.session_manager.runs_dir)
