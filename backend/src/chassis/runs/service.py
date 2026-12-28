"""What the run routes do: closing and marking runs, and following a run's log."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from ..core.timeutil import now_iso
from ..sessions.manager import SessionManager
from .registry import RunRegistry
from .schemas import ChassisEvent, RunSummary

SNAPSHOT_EVENTS = 200
POLL_INTERVAL_S = 0.5  # while the run is producing output
IDLE_POLL_MAX_S = 3.0  # the poll backs off to this when the log stays quiet
ACTIVE_WINDOW_S = 5.0  # output this recent keeps the fast poll
SUMMARY_CHECK_S = 5.0  # status re-check without a meta change (a pid can die silently)
FINISHED_STATUSES = frozenset({"done", "error"})


class RunConflict(Exception):
    """The run's state does not allow the requested action (HTTP 409)."""


# --- following a run ---


@dataclass
class Following:
    """A run opened for following: the first message and where the log reading stands."""

    summary: RunSummary
    events: list[ChassisEvent]
    seq: int
    offset: int

    def first_message(self) -> dict[str, Any]:
        return {
            "type": "snapshot",
            "summary": self.summary.model_dump(mode="json"),
            "events": [event.model_dump(mode="json") for event in self.events],
        }


async def open_following(registry: RunRegistry, run_id: str) -> Following:
    """Summary and the last events of the run; ValueError/FileNotFoundError when it is unknown."""
    summary = await asyncio.to_thread(registry.summary, run_id)
    events, seq, offset = await asyncio.to_thread(registry.snapshot, run_id, SNAPSHOT_EVENTS)
    return Following(summary, events, seq, offset)


async def follow(
    registry: RunRegistry, run_id: str, following: Following, disconnected: asyncio.Event
) -> AsyncIterator[dict[str, Any]]:
    """New events and status changes as messages, until the client is gone."""
    status = following.summary.effective_status
    seq, offset = following.seq, following.offset
    meta_sig = _meta_signature(registry, run_id)
    interval = POLL_INTERVAL_S
    last_output = last_check = time.monotonic()
    while not disconnected.is_set():
        await asyncio.sleep(interval)
        if disconnected.is_set():
            break
        # Registry reads touch the filesystem and probe pids: keep them off the event loop.
        fresh, seq, offset = await asyncio.to_thread(registry.read_appended, run_id, offset, seq)
        now = time.monotonic()
        if fresh:
            last_output = now
            yield {"type": "events", "events": [event.model_dump(mode="json") for event in fresh]}
        sig = _meta_signature(registry, run_id)
        if not fresh and sig == meta_sig and now - last_check < SUMMARY_CHECK_S:
            interval = _next_interval(interval, now - last_output)
            continue
        meta_sig, last_check, interval = sig, now, POLL_INTERVAL_S
        current = await asyncio.to_thread(registry.summary, run_id)
        if current.effective_status != status:
            status = current.effective_status
            yield {"type": "summary", "summary": current.model_dump(mode="json")}


def _meta_signature(registry: RunRegistry, run_id: str) -> tuple[int, int] | None:
    """Size and mtime of the run's meta file; ``None`` when it has none (external runs)."""
    try:
        stat = registry.meta_path(run_id).stat()
    except (OSError, ValueError):
        return None
    return stat.st_size, stat.st_mtime_ns


def _next_interval(current: float, quiet_s: float) -> float:
    """Fast while the log is active, doubling up to ``IDLE_POLL_MAX_S`` once it goes quiet."""
    if quiet_s < ACTIVE_WINDOW_S:
        return POLL_INTERVAL_S
    return min(IDLE_POLL_MAX_S, current * 2)


# --- closing and marking ---


async def stop_run(
    registry: RunRegistry,
    manager: SessionManager | None,
    run_id: str,
) -> RunSummary:
    """Close a chassis session, or mark a leftover legacy run stopped."""
    summary = await asyncio.to_thread(registry.summary, run_id)
    if summary.kind == "external":
        raise RunConflict("external sessions are read-only")
    if summary.effective_status in FINISHED_STATUSES:
        raise RunConflict(f"run already finished: {summary.effective_status}")

    if summary.kind == "session":
        session = manager.maybe_get(run_id) if manager is not None else None
        if session is not None:
            await session.close()
            return await asyncio.to_thread(registry.summary, run_id)
        return await asyncio.to_thread(
            registry.update_meta,
            run_id,
            status="done",
            ended_at=now_iso(),
            live=False,
        )

    return await asyncio.to_thread(
        registry.update_meta,
        run_id,
        status="done",
        ended_at=now_iso(),
        stopped=True,
    )


async def mark_done(
    registry: RunRegistry,
    manager: SessionManager | None,
    run_id: str,
) -> RunSummary:
    """Force a finished status on runs the user considers closed."""
    summary = await asyncio.to_thread(registry.summary, run_id)
    if summary.kind == "external":
        return await _hide_external(registry, run_id, summary)
    status = summary.effective_status
    if status == "done":
        raise RunConflict("run already done")

    if summary.kind == "session":
        session = manager.maybe_get(run_id) if manager is not None else None
        if session is not None:
            await session.close()
            return await asyncio.to_thread(registry.summary, run_id)
        changes: dict[str, Any] = {"status": "done", "live": False}
        if summary.ended_at is None:
            changes["ended_at"] = now_iso()
        return await asyncio.to_thread(registry.update_meta, run_id, **changes)

    eligible = status in ("error", "lost") or (summary.kind == "worker" and status == "idle")
    if not eligible:
        raise RunConflict(f"cannot mark done: status {status}")
    changes = {"status": "done"}
    if summary.ended_at is None:
        changes["ended_at"] = now_iso()
    return await asyncio.to_thread(registry.update_meta, run_id, **changes)


async def _hide_external(registry: RunRegistry, run_id: str, summary: RunSummary) -> RunSummary:
    """Hide an idle external session from the list; live ones stay visible."""
    external = registry.external
    if external is None:
        raise FileNotFoundError(run_id)
    if await asyncio.to_thread(external.is_live, run_id):
        raise RunConflict("external session is live")
    await asyncio.to_thread(external.hide, run_id)
    return summary
