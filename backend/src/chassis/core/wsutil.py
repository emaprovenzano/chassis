"""WebSocket helpers shared by the routes that stream to the UI."""

from __future__ import annotations

import asyncio

from fastapi import WebSocket, WebSocketDisconnect


async def watch_client(websocket: WebSocket, disconnected: asyncio.Event) -> None:
    """Set *disconnected* when the client closes (what it sends is not used)."""
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
    except (WebSocketDisconnect, RuntimeError):
        pass
    disconnected.set()
