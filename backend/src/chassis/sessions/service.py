"""What the session routes do beyond calling the manager: the history cursor and the live feed."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from ..connections.connection import UnknownConnection
from ..runs.schemas import RunSummary
from .errors import SessionError
from .manager import SessionManager
from .schemas import CreateSessionRequest, HistoryPage

QUEUE_POLL_S = 0.5


class InvalidCursor(ValueError):
    """The history cursor is not a non-negative integer."""


class UnknownConnectionChoice(SessionError):
    """The request names a connection that is not configured."""


async def create(manager: SessionManager, body: CreateSessionRequest) -> RunSummary:
    try:
        return await manager.create(
            connection=body.connection,
            model=body.model,
            permission_mode=body.permission_mode,
            title=body.title,
            kind=body.kind,
            effort=body.effort,
        )
    except UnknownConnection:
        raise UnknownConnectionChoice(
            f"unknown connection: {body.connection}; pick one in Settings > Models"
        ) from None


def parse_cursor(before: str | None) -> int | None:
    if before is None:
        return None
    try:
        cursor = int(before)
    except ValueError:
        raise InvalidCursor(before) from None
    if cursor < 0:
        raise InvalidCursor(before)
    return cursor


async def history(
    manager: SessionManager, session_id: str, before: str | None, messages: int
) -> HistoryPage:
    events, next_cursor, total = await manager.history(session_id, parse_cursor(before), messages)
    return HistoryPage(
        events=events,
        next_cursor=None if next_cursor is None else str(next_cursor),
        total_messages=total,
    )


async def feed(
    manager: SessionManager,
    session_id: str,
    queue: asyncio.Queue[dict[str, Any]],
    disconnected: asyncio.Event,
) -> AsyncIterator[dict[str, Any]]:
    """The snapshot, then every broadcast of the session, with no event sent twice."""
    # Subscribe (the caller did) before snapshotting so nothing between the two is lost.
    summary, events, approvals = await manager.snapshot(session_id)
    yield {
        "type": "snapshot",
        "summary": summary.model_dump(mode="json"),
        "events": [event.model_dump(mode="json") for event in events],
        "approvals": [approval.model_dump(mode="json") for approval in approvals],
    }
    last_seq = max((event.seq for event in events), default=-1)
    while not disconnected.is_set():
        message = await _next_message(queue)
        if message is None:
            continue
        if message.get("type") == "events":
            fresh = [
                event for event in message.get("events", []) if int(event.get("seq", -1)) > last_seq
            ]
            if not fresh:
                continue
            last_seq = int(fresh[-1]["seq"])
            message = {**message, "events": fresh}
        yield message


async def _next_message(queue: asyncio.Queue[dict[str, Any]]) -> dict[str, Any] | None:
    """Wait briefly for a broadcast; ``None`` when the queue stayed empty."""
    try:
        async with asyncio.timeout(QUEUE_POLL_S):
            return await queue.get()
    except TimeoutError:
        return None
