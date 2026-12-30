"""In a Trusted project a read or search inside the session's roots asks no card."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from chassis.core import logs
from chassis.engines.base import PermissionDecision, PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.approvals import Approvals


async def _noop() -> None:
    return None


def _approvals(tmp_path: Path, *, trusted: bool) -> Approvals:
    root = tmp_path / "project"
    root.mkdir(exist_ok=True)
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "demo-notes"
    worktrees.mkdir(exist_ok=True)
    meta.mkdir(exist_ok=True)
    return Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=root,
        trusted=lambda: trusted,
        mode=lambda: "default",
        own_roots=(root, worktrees, meta),
    )


def _decide(
    approvals: Approvals,
    tool_name: str,
    tool_input: dict[str, Any],
    kind: str | None = None,
    locations: list[dict[str, str]] | None = None,
) -> tuple[PermissionDecision, bool]:
    call: dict[str, Any] = {"name": tool_name, "rawInput": tool_input}
    if kind is not None:
        call["kind"] = kind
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
            await approvals.resolve(approvals.pending()[0].approval_id, "deny", None)
        return await task, asked

    return asyncio.run(scenario())


def test_a_read_inside_the_worktrees_asks_no_card_and_logs_project_read(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    approvals = _approvals(tmp_path, trusted=True)
    path = tmp_path / "worktrees" / "S-00001" / "proj" / "app.py"
    decision, asked = _decide(
        approvals, "Read", {"file_path": str(path)}, "read", [{"path": str(path)}]
    )
    assert asked is False
    assert decision.behavior == "allow"
    auto = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
        and "reason=project_read" in record.getMessage()
    ]
    assert auto
    assert str(path) not in auto[-1].getMessage()


def test_a_search_inside_the_meta_dir_asks_no_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, trusted=True)
    path = tmp_path / "demo-notes" / "specs" / "S-00001.md"
    decision, asked = _decide(
        approvals, "Glob", {"path": str(path)}, "search", [{"path": str(path)}]
    )
    assert asked is False
    assert decision.behavior == "allow"


def test_a_read_with_one_path_outside_gets_a_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, trusted=True)
    inside = tmp_path / "worktrees" / "S-00001" / "app.py"
    outside = tmp_path / "elsewhere" / "secret.txt"
    _decision, asked = _decide(
        approvals,
        "Read",
        {"file_path": str(inside)},
        "read",
        [{"path": str(inside)}, {"path": str(outside)}],
    )
    assert asked is True


def test_a_read_with_no_path_gets_a_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, trusted=True)
    _decision, asked = _decide(approvals, "Read", {}, "read")
    assert asked is True


def test_a_read_in_a_restricted_project_gets_a_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, trusted=False)
    path = tmp_path / "worktrees" / "S-00001" / "app.py"
    _decision, asked = _decide(
        approvals, "Read", {"file_path": str(path)}, "read", [{"path": str(path)}]
    )
    assert asked is True


def test_an_edit_inside_the_project_still_gets_a_card(tmp_path: Path) -> None:
    approvals = _approvals(tmp_path, trusted=True)
    path = tmp_path / "project" / "app.py"
    _decision, asked = _decide(
        approvals, "Write", {"file_path": str(path)}, "edit", [{"path": str(path)}]
    )
    assert asked is True


def test_an_antigravity_read_file_with_a_capital_path_asks_no_card(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    approvals = _approvals(tmp_path, trusted=True)
    path = tmp_path / "worktrees" / "S-00001" / "acme-api" / "app" / "main.py"
    decision, asked = _decide(approvals, "read_file", {"Path": str(path)}, "read")
    assert asked is False
    assert decision.behavior == "allow"
    auto = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "approval.auto"
        and "reason=project_read" in record.getMessage()
    ]
    assert auto


def test_a_read_of_the_own_attached_files_asks_no_card_but_another_sessions_asks(
    tmp_path: Path,
) -> None:
    own = tmp_path / "state" / "runs" / "S-1.files"
    other = tmp_path / "state" / "runs" / "S-2.files"
    own.mkdir(parents=True)
    other.mkdir(parents=True)
    approvals = Approvals(
        session_id="S-1",
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path / "project",
        trusted=lambda: True,
        mode=lambda: "default",
        own_roots=(tmp_path / "project", tmp_path / "worktrees", tmp_path / "meta", own),
    )

    inside = own / "att-0123456789abcdef" / "photo.png"
    decision, asked = _decide(
        approvals, "Read", {"file_path": str(inside)}, "read", [{"path": str(inside)}]
    )
    assert asked is False
    assert decision.behavior == "allow"

    outside = other / "att-0123456789abcdef" / "photo.png"
    _decision, asked_other = _decide(
        approvals, "Read", {"file_path": str(outside)}, "read", [{"path": str(outside)}]
    )
    assert asked_other is True
