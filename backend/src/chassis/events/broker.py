"""One producer for the global event stream, shared by every subscriber.

The snapshot (all projects' activity) is computed once per tick whatever the number of
connected clients, and each client is sent only the snapshots that differ from the last one.
The producer runs only while somebody is subscribed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

log = logging.getLogger("chassis.events.broker")


class EventsBroker:
    def __init__(
        self,
        compute: Callable[[], dict[str, Any]],
        *,
        interval_s: float = 2.0,
        heartbeat_s: float = 15.0,
        wake_s: float = 1.0,
    ) -> None:
        self._compute = compute
        self.interval_s = interval_s
        self.heartbeat_s = heartbeat_s
        self.wake_s = wake_s  # how often a waiting subscriber checks whether the server stops
        self._subscribers: set[asyncio.Event] = set()
        self._task: asyncio.Task[None] | None = None
        self._data: str | None = None
        self._version = 0
        #: The controlled stop in progress: sent to every subscriber as ``stopping``.
        self._stop_state: dict[str, Any] | None = None
        self._stop_version = 0
        self._closed = False
        self.ticks = 0
        self.changes = 0
        self.last_tick_ms = 0.0
        self.max_tick_ms = 0.0

    def stats(self) -> dict[str, Any]:
        return {
            "subscribers": len(self._subscribers),
            "producer_running": self._task is not None,
            "ticks": self.ticks,
            "changes": self.changes,
            "last_tick_ms": round(self.last_tick_ms, 2),
            "max_tick_ms": round(self.max_tick_ms, 2),
            "interval_s": self.interval_s,
        }

    def close(self) -> None:
        """End every open stream now (before the server exits, so none is cancelled)."""
        self._closed = True
        for wake in self._subscribers:
            wake.set()

    def set_stop_state(self, state: dict[str, Any]) -> None:
        """Tell every connected UI how far the stop is (called from the server's loop)."""
        self._stop_state = state
        self._stop_version += 1
        for wake in self._subscribers:
            wake.set()

    async def subscribe(self, stopping: Callable[[], bool]) -> AsyncIterator[str]:
        """SSE text chunks until the client leaves or the server stops."""
        wake = asyncio.Event()
        self._subscribers.add(wake)
        loop = asyncio.get_running_loop()
        if self._task is None or self._task.done() or self._task.get_loop() is not loop:
            self._data = None
            self._task = loop.create_task(self._produce())
        sent = -1
        sent_stop = 0
        idle = 0.0
        try:
            while not stopping() and not self._closed:
                if self._stop_state is not None and self._stop_version != sent_stop:
                    sent_stop, idle = self._stop_version, 0.0
                    yield f"event: stopping\ndata: {json.dumps(self._stop_state)}\n\n"
                    continue
                if self._data is not None and self._version != sent:
                    sent, idle = self._version, 0.0
                    yield f"event: projects\ndata: {self._data}\n\n"
                    continue
                if idle >= self.heartbeat_s:
                    idle = 0.0
                    yield ": keep-alive\n\n"
                wake.clear()
                try:
                    await asyncio.wait_for(wake.wait(), timeout=self.wake_s)
                except TimeoutError:
                    idle += self.wake_s
        finally:
            self._subscribers.discard(wake)

    async def _produce(self) -> None:
        while self._subscribers:
            started = time.perf_counter()
            data: str | None
            try:
                data = json.dumps(await asyncio.to_thread(self._compute), sort_keys=True)
            except Exception:  # noqa: BLE001 - keep serving the last snapshot
                log.exception("event snapshot failed")
                data = self._data
            took = (time.perf_counter() - started) * 1000
            self.ticks += 1
            self.last_tick_ms = took
            self.max_tick_ms = max(self.max_tick_ms, took)
            changed = data is not None and data != self._data
            if changed:
                self._data = data
                self._version += 1
                self.changes += 1
                for wake in self._subscribers:
                    wake.set()
            log.debug(
                "events tick %d: %.1f ms, %d subscribers, changed=%s",
                self.ticks,
                took,
                len(self._subscribers),
                changed,
            )
            await asyncio.sleep(self.interval_s)
        self._task = None
