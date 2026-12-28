"""The global event stream (server-sent events) and its stats."""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter()


@router.get("/api/events")
async def events(request: Request) -> StreamingResponse:
    stopping = getattr(request.app.state, "is_stopping", lambda: False)
    return StreamingResponse(
        request.app.state.events_broker.subscribe(stopping),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/api/events/stats")
def events_stats(request: Request) -> dict[str, Any]:
    """Subscribers and producer tick timings; for measuring idle cost."""
    return cast(dict[str, Any], request.app.state.events_broker.stats())
