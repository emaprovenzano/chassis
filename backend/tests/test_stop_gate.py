"""StopGate answers 404 as soon as the server is stopping."""

from __future__ import annotations

import asyncio
from typing import Any

from chassis.commands.server import StopGate


async def _call(gate: StopGate, scope_type: str = "http") -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await gate({"type": scope_type}, receive, send)
    return sent


async def _ok(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def test_passes_requests_through_until_stopping() -> None:
    gate = StopGate(_ok)
    assert asyncio.run(_call(gate))[0]["status"] == 200
    gate.stopping = True
    assert asyncio.run(_call(gate))[0]["status"] == 404


def test_websocket_is_closed_when_stopping() -> None:
    gate = StopGate(_ok)
    gate.stopping = True
    assert asyncio.run(_call(gate, "websocket")) == [{"type": "websocket.close", "code": 1001}]


def test_lifespan_is_never_blocked() -> None:
    gate = StopGate(_ok)
    gate.stopping = True
    assert asyncio.run(_call(gate, "lifespan"))[0]["status"] == 200
