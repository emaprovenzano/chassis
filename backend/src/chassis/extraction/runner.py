"""One question to a headless engine session: send the prompt, collect the answer, stop it.

The session has no tools (the launcher denies them all by policy for the ``extraction`` kind) and
this module denies every permission request on top of that, so a tool call never runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from typing import Any

from ..core import logs
from ..engines.base import (
    EngineMessage,
    EngineSession,
    PermissionDecision,
    PermissionRequest,
)
from ..runs.logline import read_line

log = logs.get("extraction")


class ExtractionFailed(RuntimeError):
    """The engine could not answer (it failed, ended without an answer or took too long)."""


@dataclass(frozen=True)
class Answer:
    text: str
    #: Context tokens and cost the agent reported (``usage_update``), when it did.
    tokens: int | None
    cost_usd: float | None


async def _deny(request: PermissionRequest) -> PermissionDecision:
    logs.event(
        "extraction",
        "tool.denied",
        level=logging.WARNING,
        tool=request.tool_name or "-",
    )
    return PermissionDecision(
        behavior="deny", message="This session has no tools: answer from the prompt only."
    )


async def ask(engine: EngineSession, prompt: str, timeout: float) -> Answer:
    """The text the agent answers to *prompt*; the engine is closed whatever happens."""
    engine.set_permission_handler(_deny)
    try:
        await engine.send(prompt)
        return await asyncio.wait_for(_collect(engine), timeout)
    except TimeoutError as exc:
        raise ExtractionFailed(f"no answer within {timeout:.0f}s") from exc
    except ExtractionFailed:
        raise
    except Exception as exc:
        raise ExtractionFailed(str(exc) or exc.__class__.__name__) from exc
    finally:
        with contextlib.suppress(Exception):
            await engine.close()


async def _collect(engine: EngineSession) -> Answer:
    parts: list[str] = []
    tokens: int | None = None
    cost: float | None = None
    seq = 0
    async for item in engine:
        if not isinstance(item, EngineMessage):
            continue  # partial text: the complete message follows
        for event in read_line(seq, json.dumps(item.data)):
            seq += 1
            update: dict[str, Any] = event.update or {}
            kind = update.get("sessionUpdate")
            if event.type == "update" and kind == "agent_message_chunk":
                content = update.get("content")
                text = content.get("text") if isinstance(content, dict) else None
                if isinstance(text, str):
                    parts.append(text)
            elif event.type == "update" and kind == "usage_update":
                used = update.get("used")
                tokens = used if isinstance(used, int) else tokens
                amount = (update.get("cost") or {}).get("amount")
                cost = float(amount) if isinstance(amount, (int, float)) else cost
            elif event.type == "turn_end":
                turn = event.turn or {}
                if turn.get("is_error"):
                    raise ExtractionFailed(str(turn.get("text") or turn.get("stopReason")))
                return Answer("".join(parts), tokens, cost)
    raise ExtractionFailed("the agent ended without an answer")
