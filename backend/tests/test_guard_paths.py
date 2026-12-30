"""The write guard checks every path a request names, not only the first one."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from chassis.core import logs
from chassis.engines.acp_permissions import answer_permission
from chassis.engines.base import EngineConfig, PermissionDecision, PermissionRequest
from chassis.engines.guard import (
    MEMORY_FILES,
    OTHER_PROJECT,
    USER_MEMORY,
    acp_denial,
    acp_write_paths,
)


def test_project_memory_second_in_locations_is_refused(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    protected = project / ".chassis" / "memory"
    calc = project / "calc.py"
    memory = protected / "x.md"
    call = {
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(calc)}, {"path": str(memory)}],
    }

    denial = acp_denial(call, None, cwd=project, protected=(protected,))

    assert denial is not None
    assert denial.code == MEMORY_FILES
    assert denial.path == ".chassis/memory/x.md"


def test_user_memory_second_in_locations_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "home"
    monkeypatch.setenv("HOME", str(elsewhere))
    monkeypatch.setenv("USERPROFILE", str(elsewhere))
    project = tmp_path / "project"
    project.mkdir()
    user_memory = tmp_path / "cfg" / "chassis" / "memory"
    calc = project / "calc.py"
    profile = user_memory / "profile.md"
    call = {
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(calc)}, {"path": str(profile)}],
    }

    denial = acp_denial(call, None, cwd=project, user_memory=user_memory)

    assert denial is not None
    assert denial.code == USER_MEMORY
    assert denial.path == str(profile.resolve())


def test_another_project_second_in_locations_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "home"
    monkeypatch.setenv("HOME", str(elsewhere))
    monkeypatch.setenv("USERPROFILE", str(elsewhere))
    project = tmp_path / "project"
    other = tmp_path / "other"
    project.mkdir()
    other.mkdir()
    calc = project / "calc.py"
    foreign = other / "app.py"
    call = {
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(calc)}, {"path": str(foreign)}],
    }

    denial = acp_denial(call, None, cwd=project, other_projects=[other], own_roots=(project,))

    assert denial is not None
    assert denial.code == OTHER_PROJECT
    assert denial.path == str(foreign.resolve())


def test_memory_only_in_the_diff_is_refused_with_an_allowed_location(tmp_path: Path) -> None:
    protected = tmp_path / ".chassis" / "memory"
    calc = tmp_path / "calc.py"
    memory = protected / "x.md"
    call = {
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(calc)}],
        "content": [{"type": "diff", "path": str(memory), "oldText": "a", "newText": "b"}],
    }

    denial = acp_denial(call, None, cwd=tmp_path, protected=(protected,))

    assert denial is not None
    assert denial.code == MEMORY_FILES
    assert denial.path == ".chassis/memory/x.md"
    assert acp_write_paths(call, None, tmp_path) == [calc.resolve(), memory.resolve()]


def test_two_allowed_files_are_not_refused(tmp_path: Path) -> None:
    protected = tmp_path / ".chassis" / "memory"
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    call = {
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(first)}, {"path": str(second)}],
        "content": [{"type": "diff", "path": str(second), "oldText": "a", "newText": "b"}],
    }

    assert acp_denial(call, None, cwd=tmp_path, protected=(protected,)) is None


def test_a_command_with_a_working_folder_in_locations_is_not_a_write(tmp_path: Path) -> None:
    protected = tmp_path / ".chassis" / "memory"
    tool_input = {"command": "ls", "workdir": str(tmp_path)}
    call = {
        "name": "shell",
        "kind": "execute",
        "locations": [{"path": str(tmp_path)}],
        "rawInput": tool_input,
    }

    assert acp_denial(call, tool_input, cwd=tmp_path, protected=(protected,)) is None


def test_write_paths_resolve_all_groups_and_drop_duplicates(tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    call = {
        "locations": [{"path": str(first)}, {"path": str(first)}],
        "content": [
            {"type": "diff", "path": str(second), "oldText": "a", "newText": "b"},
            {"type": "diff", "path": str(first), "oldText": "a", "newText": "b"},
        ],
    }

    paths = acp_write_paths(call, {"filePath": str(second)}, tmp_path)

    assert paths == [first.resolve(), second.resolve()]


def test_the_guard_log_names_the_refused_path_when_it_is_not_the_first(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    protected = tmp_path / ".chassis" / "memory"
    calc = tmp_path / "calc.py"
    memory = protected / "x.md"
    call = {
        "toolCallId": "call-1",
        "name": "edit",
        "kind": "edit",
        "locations": [{"path": str(calc)}, {"path": str(memory)}],
    }
    options = (
        {"optionId": "a1", "name": "Allow once", "kind": "allow_once"},
        {"optionId": "r1", "name": "Reject", "kind": "reject_once"},
    )
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="a1")

    async def warn(*_args: Any, **_kwargs: Any) -> None:
        return None

    answer = asyncio.run(
        answer_permission(
            {"toolCall": call, "options": options},
            config=EngineConfig(
                cwd=tmp_path,
                model="",
                permission_mode="default",
                protected_paths=(protected,),
            ),
            handler=handler,
            cancelling=lambda: False,
            session_id="S-1",
            warn=warn,
            own_tool=None,
        )
    )

    assert answer == {"outcome": {"outcome": "selected", "optionId": "r1"}}
    assert seen == []
    denied = [record for record in caplog.records if getattr(record, "event", "") == "guard.deny"]
    assert denied
    assert ".chassis/memory/x.md" in denied[-1].getMessage()
