"""Answering an ACP agent's ``session/request_permission``."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from ..acp.permissions import option_for_decision
from ..core import logs
from .acp_common import guard_path, text_of
from .base import EngineConfig, PermissionHandler, PermissionRequest
from .guard import acp_denial

Warn = Callable[..., Awaitable[None]]


async def answer_permission(
    params: dict[str, Any],
    *,
    config: EngineConfig,
    handler: PermissionHandler | None,
    cancelling: Callable[[], bool],
    session_id: str | None,
    warn: Warn,
    own_tool: str | None,
) -> Any:
    """The guard, the policy and the user's approval for a permission request.

    *cancelling* is asked again after the user answered: a turn can be interrupted meanwhile.
    """
    options = tuple(option for option in params.get("options") or () if isinstance(option, dict))
    tool_call = params.get("toolCall")
    tool_call = tool_call if isinstance(tool_call, dict) else None
    cancelled = {"outcome": {"outcome": "cancelled"}}
    if cancelling() or handler is None:
        return cancelled
    raw_input = tool_call.get("rawInput") if tool_call else None
    raw_input = raw_input if isinstance(raw_input, dict) else None
    other_projects = config.other_projects() if config.other_projects is not None else ()
    denial = acp_denial(
        tool_call,
        raw_input,
        cwd=config.cwd,
        protected=config.protected_paths,
        user_memory=config.user_memory_dir,
        other_projects=other_projects,
        own_roots=config.own_roots,
    )
    if denial is not None:
        logs.event(
            "acp",
            "guard.deny",
            level=logs.AI_SUPP,
            session=session_id,
            tool=text_of(tool_call.get("name")) if tool_call else None,
            path=guard_path(tool_call, raw_input, config.cwd, denial.path),
            code=denial.code,
            reason=denial.message,
        )
        await warn(
            "write denied",
            denial.message,
            code=denial.code,
            path=denial.path,
            toolCallId=text_of(tool_call.get("toolCallId")) if tool_call else None,
        )
        _option, option_id = option_for_decision(options, "deny")
        if option_id is None:
            return cancelled
        return {"outcome": {"outcome": "selected", "optionId": option_id}}
    if own_tool is not None:
        logs.event(
            "acp",
            "approval.auto",
            level=logs.AI_SUPP,
            session=session_id,
            tool=own_tool,
            reason="chassis_tool",
        )
        _option, option_id = option_for_decision(options, "allow")
        if option_id is None:
            return cancelled
        return {"outcome": {"outcome": "selected", "optionId": option_id}}
    request = PermissionRequest(
        tool_name=text_of(tool_call.get("name")) if tool_call else None,
        tool_input=raw_input,
        tool_use_id=text_of(tool_call.get("toolCallId")) if tool_call else None,
        options=options,
        tool_call=tool_call,
    )
    try:
        decision = await handler(request)
    except asyncio.CancelledError:
        raise
    except Exception:
        return cancelled
    if cancelling():
        return cancelled
    option_id = decision.option_id
    if option_id is None:
        _option, option_id = option_for_decision(
            options, "allow" if decision.behavior == "allow" else "deny"
        )
    if option_id is None:
        return cancelled
    return {"outcome": {"outcome": "selected", "optionId": option_id}}
