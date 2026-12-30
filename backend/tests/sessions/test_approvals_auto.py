"""In auto the chassis answers every request, but the guard still denies memory."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from chassis.core import logs
from chassis.engines.acp_permissions import answer_permission
from chassis.engines.base import EngineConfig, PermissionDecision, PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.approvals import Approvals

OPTIONS = (
    {"optionId": "a1", "name": "Allow once", "kind": "allow_once"},
    {"optionId": "r1", "name": "Reject", "kind": "reject_once"},
)


async def _noop() -> None:
    return None


def _approvals(
    tmp_path: Path,
    *,
    mode: str,
    trusted: bool,
    reviewed: bool = False,
    session_id: str = "s",
    own_roots: tuple[Path, ...] | None = None,
    attachments_root: Path | None = None,
) -> Approvals:
    return Approvals(
        session_id=session_id,
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: trusted,
        mode=lambda: mode,
        own_roots=(tmp_path,) if own_roots is None else own_roots,
        reviewed=lambda: reviewed,
        attachments_root=attachments_root,
    )


def _decide(
    approvals: Approvals,
    tool_name: str,
    tool_input: dict[str, Any],
    kind: str,
    locations: list[dict[str, str]] | None = None,
    answer: str = "deny",
) -> tuple[PermissionDecision, bool]:
    call: dict[str, Any] = {"name": tool_name, "kind": kind, "rawInput": tool_input}
    if locations is not None:
        call["locations"] = locations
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
            await approvals.resolve(approvals.pending()[0].approval_id, answer, None)
        return await task, asked

    return asyncio.run(scenario())


def test_auto_allows_a_compound_shell_command_without_a_card(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    approvals = _approvals(tmp_path, mode="auto", trusted=True)

    decision, asked = _decide(approvals, "Bash", {"command": "git status; touch x"}, "execute")

    assert asked is False
    assert decision.behavior == "allow"
    auto = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
        and "reason=auto_mode" in record.getMessage()
    ]
    assert auto
    assert "git status; touch x" in auto[-1].getMessage()


def test_with_the_reviewer_a_command_gets_a_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, mode="auto", trusted=True, reviewed=True)

    decision, asked = _decide(approvals, "Bash", {"command": "git status; touch x"}, "execute")

    assert asked is True
    assert decision.behavior == "deny"


def test_with_the_reviewer_an_edit_inside_the_project_passes_without_a_card(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    approvals = _approvals(tmp_path, mode="auto", trusted=True, reviewed=True)
    target = tmp_path / "app.py"

    decision, asked = _decide(
        approvals, "Write", {"file_path": str(target), "content": "x"}, "edit"
    )

    assert asked is False
    assert decision.behavior == "allow"
    auto = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
        and "reason=auto_own_edit" in record.getMessage()
    ]
    assert auto


def test_with_the_reviewer_an_edit_outside_the_project_gets_a_card(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside" / "app.py"
    approvals = _approvals(project, mode="auto", trusted=True, reviewed=True, own_roots=(project,))

    decision, asked = _decide(
        approvals, "Write", {"file_path": str(outside), "content": "x"}, "edit"
    )

    assert asked is True
    assert decision.behavior == "deny"


@pytest.mark.parametrize(
    ("tool_name", "tool_input", "kind", "locations"),
    [
        ("Write", {"content": "x"}, "edit", None),
        (
            "Write",
            {"file_path": "link/app.py", "content": "x"},
            "edit",
            None,
        ),
        (
            "Write",
            {"file_path": "app.py", "content": "x"},
            "edit",
            [{"path": "../outside/app.py"}],
        ),
        ("helper", {"file_path": "app.py", "content": "x"}, "other", None),
        ("Write", {"file_path": "app.py", "content": "x", "other": "y"}, "edit", None),
    ],
)
def test_with_the_reviewer_doubtful_edits_ask_a_card(
    tmp_path: Path,
    tool_name: str,
    tool_input: dict[str, Any],
    kind: str,
    locations: list[dict[str, str]] | None,
) -> None:
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    (project / "link").symlink_to(outside)
    approvals = _approvals(project, mode="auto", trusted=True, reviewed=True, own_roots=(project,))

    decision, asked = _decide(approvals, tool_name, tool_input, kind, locations)

    assert asked is True
    assert decision.behavior == "deny"


def test_with_the_reviewer_a_write_in_the_attachments_folder_asks(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    attachments = tmp_path / "runs" / "s.files"
    attachments.mkdir(parents=True)
    approvals = _approvals(
        project,
        mode="auto",
        trusted=True,
        reviewed=True,
        own_roots=(project, attachments),
    )

    decision, asked = _decide(
        approvals,
        "Write",
        {"file_path": str(attachments / "photo.png"), "content": "x"},
        "edit",
    )

    assert asked is True
    assert decision.behavior == "deny"


def test_with_the_reviewer_project_reads_read_only_commands_and_always_still_pass(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    approvals = _approvals(tmp_path, mode="auto", trusted=True, reviewed=True)

    read_decision, read_asked = _decide(
        approvals, "Read", {"file_path": str(tmp_path / "app.py")}, "read"
    )
    command_decision, command_asked = _decide(
        approvals, "Bash", {"command": "cat app.py"}, "execute"
    )
    first_decision, first_asked = _decide(
        approvals, "Bash", {"command": "pytest -q"}, "execute", answer="allow_always"
    )
    always_decision, always_asked = _decide(approvals, "Bash", {"command": "pytest -q"}, "execute")

    assert read_asked is False and read_decision.behavior == "allow"
    assert command_asked is False and command_decision.behavior == "allow"
    assert first_asked is True and first_decision.behavior == "allow"
    # "Always allow" still covers the request once granted, even under the reviewer.
    assert always_asked is False and always_decision.behavior == "allow"
    reasons = [
        record.getMessage()
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
    ]
    assert any("reason=project_read" in line for line in reasons)
    assert any("reason=read_only_command" in line for line in reasons)
    assert any(getattr(record, "event", "") == "permission.always" for record in caplog.records)


def test_with_the_reviewer_a_chassis_tool_passes(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, mode="auto", trusted=True, reviewed=True)

    decision, asked = _decide(approvals, "mcp__chassis__send_message", {"text": "x"}, "execute")

    assert asked is False
    assert decision.behavior == "allow"


def test_the_same_compound_command_asks_in_default(tmp_path: Path) -> None:
    _decision, asked = _decide(
        _approvals(tmp_path, mode="default", trusted=True),
        "Bash",
        {"command": "git status; touch x"},
        "execute",
    )
    assert asked is True


def test_auto_in_a_restricted_project_still_asks(tmp_path: Path) -> None:
    _decision, asked = _decide(
        _approvals(tmp_path, mode="auto", trusted=False),
        "Bash",
        {"command": "git status; touch x"},
        "execute",
    )
    assert asked is True


def test_the_guard_denies_a_memory_write_in_auto(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    meta = tmp_path / "demo-notes"
    protected = meta / "memory"
    tool_call = {
        "toolCallId": "call-1",
        "name": "write_file",
        "kind": "edit",
        "rawInput": {"path": str(protected / "x.md")},
    }
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="a1")

    async def warn(*_args: Any, **_kwargs: Any) -> None:
        return None

    config = EngineConfig(
        cwd=tmp_path,
        model="",
        permission_mode="auto",
        protected_paths=(protected,),
        own_roots=(tmp_path, meta),
    )
    answer = asyncio.run(
        answer_permission(
            {"toolCall": tool_call, "options": OPTIONS},
            config=config,
            handler=handler,
            cancelling=lambda: False,
            session_id="S-1",
            warn=warn,
            own_tool=None,
        )
    )

    assert answer == {"outcome": {"outcome": "selected", "optionId": "r1"}}
    assert seen == []
    assert any(getattr(record, "event", "") == "guard.deny" for record in caplog.records)


def test_with_the_reviewer_a_memory_edit_is_refused_before_a_card(tmp_path: Path) -> None:
    meta = tmp_path / "demo-notes"
    protected = meta / "memory"
    protected.mkdir(parents=True)
    tool_call = {
        "toolCallId": "call-1",
        "name": "write_file",
        "kind": "edit",
        "rawInput": {"path": str(protected / "x.md")},
    }
    asked = False

    async def handler(request: PermissionRequest) -> PermissionDecision:
        nonlocal asked
        asked = True
        return PermissionDecision(behavior="allow", option_id="a1")

    async def warn(*_args: Any, **_kwargs: Any) -> None:
        return None

    config = EngineConfig(
        cwd=tmp_path,
        model="",
        permission_mode="auto",
        protected_paths=(protected,),
        own_roots=(tmp_path, meta),
    )
    answer = asyncio.run(
        answer_permission(
            {"toolCall": tool_call, "options": OPTIONS},
            config=config,
            handler=handler,
            cancelling=lambda: False,
            session_id="S-1",
            warn=warn,
            own_tool=None,
        )
    )

    assert answer == {"outcome": {"outcome": "selected", "optionId": "r1"}}
    assert asked is False


def test_a_secret_past_the_reference_cut_is_redacted_before_cutting(tmp_path: Path) -> None:
    references: list[str] = []
    approvals = Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: True,
        mode=lambda: "default",
        own_roots=(tmp_path,),
        on_denied=references.append,
    )
    secret = "sk-ant-" + "a" * 24
    command = "x" * 100 + " --token " + secret
    call = {"name": "Bash", "kind": "execute", "rawInput": {"command": command}}
    request = PermissionRequest(
        tool_name="Bash", tool_input={"command": command}, tool_use_id="t1", tool_call=call
    )

    async def scenario() -> None:
        task = asyncio.create_task(approvals.on_permission(request))
        for _ in range(1000):
            if approvals.pending():
                break
            await asyncio.sleep(0)
        await approvals.resolve(approvals.pending()[0].approval_id, "deny", None)
        await task

    asyncio.run(scenario())

    reference = references[0]
    assert "***" in reference
    assert "sk-ant" not in reference and "aaaa" not in reference
    assert len(reference) <= 120


def test_the_read_only_command_logged_is_redacted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    secret = "sk-abcdefghijklmnopqrstuvwxyz"
    approvals = Approvals(
        session_id="s",
        redactor=Redactor([secret]),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: True,
        mode=lambda: "default",
        own_roots=(tmp_path,),
    )

    decision, asked = _decide(approvals, "Bash", {"command": f"echo {secret}"}, "execute")

    assert asked is False and decision.behavior == "allow"
    auto = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
        and "reason=read_only_command" in record.getMessage()
    ]
    assert auto
    assert secret not in auto[-1].getMessage()
    assert "echo ***" in auto[-1].getMessage()
