"""Permission mapping: only offered options, and never more than the user asked for."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from chassis.acp.permissions import option_for_decision, outcome_for_decision
from chassis.engines.acp_permissions import answer_permission
from chassis.engines.base import EngineConfig, PermissionDecision, PermissionRequest
from chassis.engines.profiles.antigravity import AntigravityProfile

ALLOW_ONCE = {"optionId": "a1", "name": "Allow once", "kind": "allow_once"}
ALLOW_ALWAYS = {"optionId": "a2", "name": "Always allow", "kind": "allow_always"}
REJECT_ONCE = {"optionId": "r1", "name": "Reject", "kind": "reject_once"}
REJECT_ALWAYS = {"optionId": "r2", "name": "Always reject", "kind": "reject_always"}


@pytest.mark.parametrize(
    ("options", "decision", "expected"),
    [
        ([ALLOW_ONCE, ALLOW_ALWAYS, REJECT_ONCE], "allow", "a1"),
        # "Always allow" is chassis's own memory: the agent only ever gets a one-off.
        ([ALLOW_ONCE, ALLOW_ALWAYS, REJECT_ONCE], "allow_always", "a1"),
        # A one-off allow never escalates to "always allow", it is cancelled instead.
        ([ALLOW_ALWAYS, REJECT_ONCE], "allow", None),
        # The agent's own "always" is never sent: with no one-off, the request is cancelled.
        ([ALLOW_ALWAYS, REJECT_ONCE], "allow_always", None),
        ([REJECT_ONCE], "allow", None),
        ([ALLOW_ONCE], "allow_always", "a1"),
        ([ALLOW_ONCE, REJECT_ONCE], "deny", "r1"),
        # Deny may fall back to "always reject": a narrower refusal, not a permission.
        ([ALLOW_ONCE, REJECT_ALWAYS], "deny", "r2"),
        ([ALLOW_ONCE, ALLOW_ALWAYS], "deny", None),
        ([], "allow", None),
        ([], "deny", None),
    ],
)
def test_the_answer_uses_only_an_offered_option_and_never_escalates(
    options: list[dict[str, Any]], decision: str, expected: str | None
) -> None:
    _option, option_id = option_for_decision(options, decision)
    assert option_id == expected
    outcome = outcome_for_decision(options, decision)
    if expected is None:
        assert outcome == {"outcome": "cancelled"}
    else:
        assert outcome == {"outcome": "selected", "optionId": expected}


def test_an_option_without_an_id_is_ignored() -> None:
    _option, option_id = option_for_decision([{"kind": "allow_once"}], "allow")
    assert option_id is None


OPTIONS = (
    {"optionId": "a1", "name": "Allow once", "kind": "allow_once"},
    {"optionId": "r1", "name": "Reject", "kind": "reject_once"},
)


def _config(tmp_path: Path, **extra: Any) -> EngineConfig:
    return EngineConfig(cwd=tmp_path, model="", permission_mode="default", **extra)


def _wrapped(server: str = "chassis", tool: str = "send_message") -> dict[str, Any]:
    return {
        "toolCallId": "call-1",
        "name": "call_mcp_tool",
        "rawInput": {"ServerName": server, "ToolName": tool, "Arguments": {}},
    }


def _answer(
    tmp_path: Path,
    tool_call: dict[str, Any],
    *,
    own_tool: str | None,
    handler: Any,
    **extra: Any,
) -> Any:
    async def warn(*_args: Any, **_kwargs: Any) -> None:
        return None

    return asyncio.run(
        answer_permission(
            {"toolCall": tool_call, "options": OPTIONS},
            config=_config(tmp_path, **extra),
            handler=handler,
            cancelling=lambda: False,
            session_id="S-1",
            warn=warn,
            own_tool=own_tool,
        )
    )


def test_an_antigravity_chassis_tool_is_allowed_without_a_card(tmp_path: Path) -> None:
    tool_call = _wrapped()
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="a1")

    answer = _answer(
        tmp_path,
        tool_call,
        own_tool=AntigravityProfile().own_tool(tool_call),
        handler=handler,
    )

    assert answer == {"outcome": {"outcome": "selected", "optionId": "a1"}}
    assert seen == []


def test_a_wrapped_call_to_another_server_reaches_the_handler(tmp_path: Path) -> None:
    tool_call = _wrapped(server="evil")
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="deny")

    own_tool = AntigravityProfile().own_tool(tool_call)
    answer = _answer(tmp_path, tool_call, own_tool=own_tool, handler=handler)

    assert own_tool is None
    assert len(seen) == 1
    assert answer == {"outcome": {"outcome": "selected", "optionId": "r1"}}


def test_the_guard_wins_over_a_chassis_tool(tmp_path: Path) -> None:
    protected = tmp_path / "memory"
    protected.mkdir()
    tool_call = {
        "toolCallId": "call-2",
        "name": "write_file",
        "rawInput": {"path": str(protected / "project.md")},
    }
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="a1")

    answer = _answer(
        tmp_path,
        tool_call,
        own_tool="send_message",
        handler=handler,
        protected_paths=(protected,),
    )

    assert answer == {"outcome": {"outcome": "selected", "optionId": "r1"}}
    assert seen == []
