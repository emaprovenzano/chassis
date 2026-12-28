"""The controlled stop: one path for ``chassis stop``, the window close and the UI.

The check (sessions in a turn) is the caller's: :meth:`Stopper.working` lists them. Once begun, the
server refuses new work (503), cancels the running turns, extracts what the sessions learned within
a time limit, writes the sessions it could not extract to each project's pending list, and exits.
A signal skips all of this and only writes the pending list: nothing waits on a signal.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from ..core import logs
from ..events.broker import EventsBroker
from ..extraction.service import SETTLED
from ..projects.hub import Hub

EXTRACT_LIMIT_S = 60.0
CANCEL_WAIT_S = 5.0
CLOSE_FLUSH_S = 0.3


class Stopper:
    def __init__(
        self,
        hub: Hub,
        broker: EventsBroker,
        *,
        drain: Callable[[], None],
        exit_now: Callable[[], None],
        limit_s: float = EXTRACT_LIMIT_S,
    ) -> None:
        self._hub = hub
        self._broker = broker
        self._drain = drain
        self._exit = exit_now
        self._limit_s = limit_s
        self._task: asyncio.Task[None] | None = None
        #: ``{phase, done, total}`` once a stop has begun.
        self.state: dict[str, Any] | None = None

    def _managers(self) -> list[tuple[Any, Any]]:
        return [
            (runtime, manager)
            for runtime in self._hub.runtimes()
            if (manager := getattr(runtime.app.state, "session_manager", None)) is not None
        ]

    def working(self) -> list[dict[str, str]]:
        """The sessions in a turn: ``{id, title, project}``."""
        return [
            {"id": s.id, "title": s.title or "", "project": runtime.entry.name}
            for runtime, manager in self._managers()
            for s in manager.live_sessions()
            if s.is_busy()
        ]

    def begin(self) -> None:
        """Start the stop, once; a second call changes nothing."""
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._run())

    def write_pending(self) -> None:
        """The signal path: the sessions to extract go to the pending lists, nothing is run."""
        for runtime in self._hub.runtimes_with_runs():
            service = getattr(runtime.app.state, "extraction", None)
            if service is not None:
                try:
                    service.save_pending(service.stop_candidates())
                except Exception as exc:  # noqa: BLE001 - the exit must go on
                    logs.event("stop", "pending.failed", level=logging.ERROR, exc_info=exc)

    def _publish(self, phase: str, done: int = 0, total: int = 0) -> None:
        self.state = {"phase": phase, "done": done, "total": total}
        self._broker.set_stop_state(self.state)

    async def _run(self) -> None:
        try:
            self._drain()
            self._publish("cancelling")
            await self._cancel_turns()
            await self._extract()
            state = self.state or {"done": 0, "total": 0}
            self._publish("closing", state["done"], state["total"])
            await self._close_cleanly()
        except Exception:  # noqa: BLE001 - whatever happens, the server must still exit
            logs.event("stop", "run.failed", level=logging.ERROR)
        finally:
            self._exit()

    async def _close_cleanly(self) -> None:
        """Engines and event streams end before the exit, or uvicorn cancels them with an error.

        The engines go first (an agent's MCP stream stays open as long as its process lives); the
        UI hears ``closing`` and then its stream ends.
        """
        await asyncio.gather(
            *(manager.shutdown() for _, manager in self._managers()), return_exceptions=True
        )
        await asyncio.sleep(CLOSE_FLUSH_S)  # the ``closing`` event reaches the open pages
        self._broker.close()
        await asyncio.sleep(CLOSE_FLUSH_S)  # their streams return

    async def _cancel_turns(self) -> None:
        for _, manager in self._managers():
            for session in manager.live_sessions():
                if session.is_busy():
                    try:
                        await session.interrupt()
                    except Exception:  # noqa: BLE001 - it is closed with the engines anyway
                        logs.event("stop", "cancel.failed", level=logging.WARNING)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + CANCEL_WAIT_S
        while self.working() and loop.time() < deadline:
            await asyncio.sleep(0.1)

    @staticmethod
    def _log_extract(session_id: str, outcome: str) -> None:
        keep = outcome not in SETTLED
        logs.event(
            "stop",
            "extract",
            level=logging.WARNING if keep else logging.INFO,
            session=session_id,
            outcome=outcome,
            pending="yes" if keep else "no",
        )

    async def _extract(self) -> None:
        services = [
            s
            for runtime in self._hub.runtimes_with_runs()
            if (s := getattr(runtime.app.state, "extraction", None)) is not None
        ]
        jobs = [(service, sid) for service in services for sid in service.stop_candidates()]
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._limit_s
        left: list[tuple[Any, str]] = []
        self._publish("extracting", 0, len(jobs))
        for index, (service, session_id) in enumerate(jobs):
            remaining = deadline - loop.time()
            status = "timeout"
            try:
                if remaining <= 0:
                    raise TimeoutError
                outcome = await asyncio.wait_for(service.extract(session_id, "stop"), remaining)
                status = outcome.status
            except TimeoutError:
                self._log_extract(session_id, status)
                left.extend(jobs[index:])
                break
            except Exception as exc:  # noqa: BLE001 - one session's failure must not stop the others
                status = "error"
                logs.event(
                    "stop", "extract", level=logging.ERROR, session=session_id,
                    outcome=status, exc_info=exc,
                )  # fmt: skip
                left.append((service, session_id))
            else:
                self._log_extract(session_id, status)
                if status not in SETTLED:
                    left.append((service, session_id))
            self._publish("extracting", index + 1, len(jobs))
        for service in services:
            service.save_pending([sid for svc, sid in left if svc is service])
