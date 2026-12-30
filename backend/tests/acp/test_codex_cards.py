"""Codex permission requests completed with the tool call announced before them."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from chassis.engines.acp import AcpEngine
from chassis.engines.base import EngineConfig, EngineMessage, PermissionDecision, PermissionRequest
from chassis.engines.harnesses import Harness, HarnessTable

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
CODEX_MODES = "read-only,workspace-write,agent,agent-full-access"
HARNESSES = HarnessTable([Harness(id="codex", label="Codex", profile="codex")])


def make_config(
    tmp_path: Path,
    *,
    log: Path | None = None,
    protected_paths: tuple[Path, ...] = (),
    own_roots: tuple[Path, ...] = (),
) -> EngineConfig:
    return EngineConfig(
        cwd=tmp_path,
        model="",
        permission_mode="default",
        env={
            "CHASSIS_FAKE_ACP_LOG": str(log or tmp_path / "fake.log"),
            "FAKE_ACP_MODES": CODEX_MODES,
            "FAKE_ACP_CURRENT_MODE": "read-only",
        },
        harness="codex",
        executable=sys.executable,
        args=(str(FAKE_AGENT),),
        protected_paths=protected_paths,
        own_roots=own_roots,
    )


def run(coro: Any, timeout: float = 20.0) -> Any:
    return asyncio.run(asyncio.wait_for(coro, timeout))


async def collect(session: Any, *, timeout: float = 15.0) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []

    async def pump() -> None:
        async for item in session:
            if isinstance(item, EngineMessage):
                messages.append(item.data)
                if item.data.get("type") == "turn_end":
                    return

    await asyncio.wait_for(pump(), timeout)
    return messages


def records(log: Path) -> list[dict[str, Any]]:
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def answers(log: Path) -> list[dict[str, Any]]:
    return [
        entry
        for entry in records(log)
        if entry.get("client_response") == "session/request_permission"
    ]


def updates(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        message["update"]
        for message in messages
        if message.get("type") == "update" and isinstance(message.get("update"), dict)
    ]


def turn(
    config: EngineConfig, prompt: str, seen: list[PermissionRequest]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="opt-allow")

    async def scenario() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        session = await AcpEngine(HARNESSES).start(config)
        session.set_permission_handler(handler)
        try:
            await session.send(prompt)
            messages = await collect(session)
            return messages, dict(session._tool_calls)
        finally:
            await session.close()

    return run(scenario())


def test_a_codex_chassis_tool_is_allowed_without_a_card(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    seen: list[PermissionRequest] = []

    messages, remaining = turn(make_config(tmp_path, log=log), "codex-mcp", seen)

    assert seen == []
    assert remaining == {}
    assert answers(log)[-1]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }
    assert any(
        update.get("sessionUpdate") == "tool_call_update"
        and update.get("toolCallId") == "exec-5162"
        and update.get("status") == "completed"
        for update in updates(messages)
    )


def test_another_mcp_server_asks_a_card_with_the_name_and_arguments(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    seen: list[PermissionRequest] = []

    _messages, remaining = turn(make_config(tmp_path, log=log), "codex-mcp-alt", seen)

    assert len(seen) == 1
    request = seen[0]
    assert request.tool_name is None
    assert request.tool_input == {
        "server": "altro",
        "tool": "list_issues",
        "arguments": {"owner": "acme", "state": "open"},
    }
    assert request.tool_call is not None
    assert request.tool_call["title"] == "mcp.altro.list_issues"
    assert request.tool_call["_meta"] == {"is_mcp_tool_call": True}
    assert request.tool_call["status"] == "pending"
    assert request.tool_call["kind"] == "execute"
    assert answers(log)[-1]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }
    assert remaining == {}


def test_an_unknown_chassis_tool_asks_a_card(tmp_path: Path) -> None:
    seen: list[PermissionRequest] = []

    _messages, _remaining = turn(make_config(tmp_path), "codex-mcp-unknown", seen)

    assert len(seen) == 1
    assert seen[0].tool_input == {
        "server": "chassis",
        "tool": "not_a_tool",
        "arguments": {},
    }
    assert seen[0].tool_call is not None
    assert seen[0].tool_call["title"] == "mcp.chassis.not_a_tool"


def test_a_shell_command_naming_a_chassis_tool_asks_a_card(tmp_path: Path) -> None:
    seen: list[PermissionRequest] = []

    _messages, _remaining = turn(make_config(tmp_path), "codex-shell", seen)

    assert len(seen) == 1
    assert seen[0].tool_input == {"command": "echo mcp.chassis.list_sessions"}
    assert seen[0].tool_call is not None
    assert seen[0].tool_call["rawInput"] == {"command": "echo mcp.chassis.list_sessions"}


def test_a_codex_edit_asks_a_card_with_the_announced_diff(tmp_path: Path) -> None:
    calc = tmp_path / "calc.py"
    seen: list[PermissionRequest] = []

    _messages, remaining = turn(make_config(tmp_path), f"codex-edit:{calc}", seen)

    assert len(seen) == 1
    request = seen[0]
    assert request.tool_input is None
    assert request.tool_call is not None
    assert request.tool_call["title"] == "Edit files"
    assert request.tool_call["kind"] == "edit"
    assert request.tool_call["locations"] == [{"path": str(calc)}]
    assert request.tool_call["content"] == [
        {
            "type": "diff",
            "path": str(calc),
            "oldText": "def add(a, b):\n    return a - b\n",
            "newText": "def add(a, b):\n    return a + b\n",
        }
    ]
    assert remaining == {}


def test_a_memory_edit_whose_path_only_comes_from_the_announced_call_is_refused(
    tmp_path: Path,
) -> None:
    protected = tmp_path / ".chassis" / "memory"
    protected.mkdir(parents=True)
    target = protected / "project.md"
    seen: list[PermissionRequest] = []

    messages, remaining = turn(
        make_config(
            tmp_path,
            protected_paths=(protected,),
            own_roots=(tmp_path,),
        ),
        f"codex-memory-edit:{target}",
        seen,
    )

    assert seen == []
    assert remaining == {}
    assert answers(tmp_path / "fake.log")[-1]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-reject",
    }
    notices = [
        update
        for update in updates(messages)
        if update.get("sessionUpdate") == "notice" and update.get("code") == "memory_files"
    ]
    assert notices
    assert notices[-1]["title"] == "write denied"
    assert notices[-1]["path"] == ".chassis/memory/project.md"


def test_a_field_of_the_request_wins_over_the_announced_one(tmp_path: Path) -> None:
    seen: list[PermissionRequest] = []

    _messages, _remaining = turn(make_config(tmp_path), "codex-rawinput", seen)

    assert len(seen) == 1
    request = seen[0]
    assert request.tool_input == {"command": "echo request"}
    assert request.tool_call is not None
    assert request.tool_call["rawInput"] == {"command": "echo request"}
    assert request.tool_call["title"] == "Command requested"


def test_fields_from_a_later_update_complete_the_request(tmp_path: Path) -> None:
    calc = tmp_path / "calc.py"
    seen: list[PermissionRequest] = []

    _messages, _remaining = turn(make_config(tmp_path), f"codex-update:{calc}", seen)

    assert len(seen) == 1
    request = seen[0]
    assert request.tool_call is not None
    assert request.tool_call["content"] == [
        {
            "type": "diff",
            "path": str(calc),
            "oldText": "def add(a, b):\n    return a - b\n",
            "newText": "def add(a, b):\n    return a + b\n",
        }
    ]


def test_a_permission_for_an_id_never_announced_is_unchanged(tmp_path: Path) -> None:
    calc = tmp_path / "calc.py"
    seen: list[PermissionRequest] = []

    _messages, _remaining = turn(make_config(tmp_path), f"codex-unannounced:{calc}", seen)

    assert len(seen) == 1
    request = seen[0]
    assert request.tool_input == {"filePath": str(calc)}
    assert request.tool_call == {
        "toolCallId": "exec-9999",
        "title": "Edit files",
        "kind": "edit",
        "status": "pending",
        "locations": [{"path": str(calc)}],
        "rawInput": {"filePath": str(calc)},
    }


def test_nothing_of_a_call_survives_its_completion_and_a_turn_end(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    seen: list[PermissionRequest] = []

    _messages, remaining = turn(make_config(tmp_path, log=log), "codex-after-complete", seen)

    # The first request was the chassis tool, answered without a card; the second one, after
    # the call completed, has nothing announced left: it reaches the handler as a plain request.
    assert len(seen) == 1
    assert seen[0].tool_input is None
    assert seen[0].tool_call == {
        "toolCallId": "exec-5162",
        "kind": "execute",
        "status": "pending",
    }
    assert [answer["result"]["outcome"] for answer in answers(log)] == [
        {"outcome": "selected", "optionId": "opt-allow"},
        {"outcome": "selected", "optionId": "opt-allow"},
    ]
    assert remaining == {}


def test_a_call_left_open_is_forgotten_at_turn_end(tmp_path: Path) -> None:
    seen: list[PermissionRequest] = []

    _messages, remaining = turn(make_config(tmp_path), "codex-open-call", seen)

    assert seen == []
    assert remaining == {}


def test_a_two_file_edit_with_the_memory_second_is_refused_without_a_card(
    tmp_path: Path,
) -> None:
    protected = tmp_path / ".chassis" / "memory"
    protected.mkdir(parents=True)
    memory = protected / "project.md"
    calc = tmp_path / "calc.py"
    seen: list[PermissionRequest] = []

    messages, remaining = turn(
        make_config(tmp_path, protected_paths=(protected,), own_roots=(tmp_path,)),
        f"codex-memory-second:{calc}|{memory}",
        seen,
    )

    assert seen == []
    assert remaining == {}
    assert answers(tmp_path / "fake.log")[-1]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-reject",
    }
    notices = [
        update
        for update in updates(messages)
        if update.get("sessionUpdate") == "notice" and update.get("code") == "memory_files"
    ]
    assert notices
    assert notices[-1]["path"] == ".chassis/memory/project.md"
