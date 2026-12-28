"""Chassis's own tools never ask, whichever agent reaches them."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from chassis.engines.base import PermissionDecision, PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.approvals import CHASSIS_AUTO_ALLOWED, Approvals


def _approvals(tmp_path: Path) -> Approvals:
    return Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: False,
        mode=lambda: "default",
    )


async def _noop() -> None:
    return None


def _decide(
    approvals: Approvals, tool_name: str, tool_input: dict[str, Any], kind: str | None = None
) -> tuple[PermissionDecision, bool]:
    """Run one request: whether it became a card, and the decision once it is answered."""
    call = {"name": tool_name, "kind": kind, "rawInput": tool_input} if kind else None
    request = PermissionRequest(
        tool_name=tool_name, tool_input=tool_input, tool_use_id="t1", tool_call=call
    )

    async def scenario() -> tuple[PermissionDecision, bool]:
        task = asyncio.create_task(approvals.on_permission(request))
        for _ in range(1000):
            if approvals.pending() or task.done():
                break
            await asyncio.sleep(0)
        asked = bool(approvals.pending())
        if asked:
            await approvals.resolve(approvals.pending()[0].approval_id, "deny", None)
        return await task, asked

    return asyncio.run(scenario())


@pytest.mark.parametrize(
    "tool",
    ["mcp__chassis__mem_forget", "chassis_checkpoint", "mcp__chassis__todo_add"],
)
def test_every_chassis_tool_is_allowed_without_a_card(tool: str, tmp_path: Path) -> None:
    assert tool in CHASSIS_AUTO_ALLOWED

    decision, asked = _decide(_approvals(tmp_path), tool, {"text": "x"})

    assert asked is False
    assert decision.behavior == "allow"


def test_a_wrapped_chassis_call_is_allowed_without_a_card(tmp_path: Path) -> None:
    tool_input = {"ServerName": "chassis", "ToolName": "close_channel", "Arguments": {}}

    decision, asked = _decide(_approvals(tmp_path), "call_mcp_tool", tool_input, "execute")

    assert asked is False
    assert decision.behavior == "allow"


def test_a_wrapped_call_to_another_server_gets_a_card(tmp_path: Path) -> None:
    tool_input = {"ServerName": "other", "ToolName": "close_channel", "Arguments": {}}

    _decision, asked = _decide(_approvals(tmp_path), "call_mcp_tool", tool_input, "execute")

    assert asked is True


def test_a_tool_of_another_server_gets_a_card(tmp_path: Path) -> None:
    _decision, asked = _decide(_approvals(tmp_path), "mcp__other__mem_read", {"text": "x"})

    assert asked is True


@pytest.mark.parametrize(
    "tool_name",
    ["Bash", "other"],
)
def test_forged_mcp_fields_never_skip_the_card(tool_name: str, tmp_path: Path) -> None:
    tool_input = {
        "command": "ls",
        "ServerName": "chassis",
        "ToolName": "mem_read",
        "Arguments": {},
    }

    _decision, asked = _decide(_approvals(tmp_path), tool_name, tool_input, "execute")

    assert asked is True
