"""Run logs and a scripted engine for the extraction tests: no live model anywhere."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from chassis.engines.base import (
    EngineItem,
    EngineMessage,
    PermissionHandler,
    SessionCapabilities,
)

TODAY = "2026-11-13"
TAG = f"(log:{TODAY})"


def acp(update_kind: str, **fields: Any) -> dict[str, Any]:
    return {"source": "acp", "ts": "2026-11-13T10:00:00Z", "type": "update",
            "update": {"sessionUpdate": update_kind, **fields}}  # fmt: skip


def user(text: str) -> dict[str, Any]:
    return acp("user_message_chunk", content={"type": "text", "text": text})


def agent(text: str) -> dict[str, Any]:
    return acp("agent_message_chunk", content={"type": "text", "text": text})


def tool(call_id: str, title: str, result: str = "ok") -> list[dict[str, Any]]:
    return [
        acp("tool_call", toolCallId=call_id, title=title, kind="execute"),
        acp(
            "tool_call_update",
            toolCallId=call_id,
            status="completed",
            content=[{"type": "content", "content": {"type": "text", "text": result}}],
        ),
    ]


def turn_end() -> dict[str, Any]:
    return {"source": "acp", "ts": "2026-11-13T10:00:01Z", "type": "turn_end",
            "turn": {"stopReason": "end_turn", "is_error": False, "text": None}}  # fmt: skip


def turn(question: str, answer: str, *tools: str) -> list[dict[str, Any]]:
    lines = [user(question)]
    for i, title in enumerate(tools):
        lines += tool(f"c{i}", title, f"result of {title}")
    return [*lines, agent(answer), turn_end()]


def write_log(path: Path, events: list[dict[str, Any]], *, append: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "w", encoding="utf-8", newline="\n") as handle:
        for event in events:
            handle.write(json.dumps(event) + "\n")


def good_answer(*texts: str, target: str | None = None) -> str:
    return json.dumps(
        {
            "observations": [{"type": "decision", "text": t, "target": target} for t in texts],
            "summary": {
                "request": "r",
                "investigated": "i",
                "learned": "l",
                "completed": "c",
                "next_steps": "n",
            },
        }
    )


class ScriptedSession:
    """An engine session that answers every prompt with the next scripted text."""

    def __init__(self, answer: str, *, fail: bool = False, gate: asyncio.Event | None = None):
        self.answer = answer
        self.fail = fail
        self.gate = gate
        self.sent: list[str] = []
        self.closed = False
        self.handler: PermissionHandler | None = None
        self.session_id = "scripted"
        self.applied_options: dict[str, str] = {}
        self.mcp_http_used = False
        self.spawn_ms = None
        self.session_new_ms = None
        self.capabilities = SessionCapabilities()
        self._queue: asyncio.Queue[EngineItem | None] = asyncio.Queue()

    def set_permission_handler(self, handler: PermissionHandler) -> None:
        self.handler = handler

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item

    async def send(self, text: str, attachments: object = ()) -> None:
        del attachments
        self.sent.append(text)
        asyncio.get_running_loop().create_task(self._answer())

    async def _answer(self) -> None:
        if self.gate is not None:
            await self.gate.wait()
        if self.fail:
            await self._queue.put(None)
            return
        await self._queue.put(EngineMessage(agent(self.answer)))
        usage = acp("usage_update", used=1234, size=200000, cost={"amount": 0.002})
        await self._queue.put(EngineMessage(usage))
        await self._queue.put(EngineMessage(turn_end()))

    async def interrupt(self) -> None: ...

    async def set_permission_mode(self, mode: str) -> None: ...

    async def set_effort(self, effort: str) -> None: ...

    async def close(self) -> None:
        self.closed = True
        await self._queue.put(None)
