"""Every path of a multi-file request counts for "Automatico" and "Accetta sempre"."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from chassis.engines.base import PermissionDecision, PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.always_scope import always_scope
from chassis.sessions.approvals import Approvals


async def _noop() -> None:
    return None


def _approvals(
    tmp_path: Path,
    *,
    mode: str = "default",
    trusted: bool = False,
    reviewed: bool = False,
    own_roots: tuple[Path, ...] = (),
    lines: list[dict[str, Any]] | None = None,
) -> Approvals:
    return Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=(lines.append if lines is not None else lambda _line: None),
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: trusted,
        mode=lambda: mode,
        own_roots=own_roots,
        reviewed=lambda: reviewed,
    )


def _ask(
    approvals: Approvals, request: PermissionRequest, answer: str = "deny"
) -> tuple[PermissionDecision, bool]:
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


def test_with_the_reviewer_an_outside_file_only_in_the_diff_asks_a_card(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    inside = project / "app.py"
    outside = tmp_path / "outside" / "app.py"
    approvals = _approvals(project, mode="auto", trusted=True, reviewed=True, own_roots=(project,))
    tool_input = {"filePath": str(inside), "content": "x"}
    call = {
        "name": "Write",
        "kind": "edit",
        "locations": [{"path": str(inside)}],
        "content": [{"type": "diff", "path": str(outside), "oldText": "a", "newText": "b"}],
        "rawInput": tool_input,
    }
    request = PermissionRequest(
        tool_name="Write", tool_input=tool_input, tool_use_id="t1", tool_call=call
    )

    decision, asked = _ask(approvals, request)

    assert asked is True
    assert decision.behavior == "deny"


def test_always_for_project_files_does_not_cover_a_file_outside_only_in_the_diff(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    inside = project / "a.py"
    outside = tmp_path / "outside" / "a.py"
    lines: list[dict[str, Any]] = []
    approvals = _approvals(project, own_roots=(project,), lines=lines)
    tool_input = {"file_path": str(inside), "old_string": "a", "new_string": "b"}
    first = PermissionRequest(
        tool_name="Edit",
        tool_input=tool_input,
        tool_use_id="t1",
        tool_call={"kind": "edit"},
    )

    decision1, asked1 = _ask(approvals, first, answer="allow_always")
    assert asked1 is True
    assert decision1.behavior == "allow"

    second = PermissionRequest(
        tool_name="Edit",
        tool_input=tool_input,
        tool_use_id="t2",
        tool_call={
            "kind": "edit",
            "content": [{"type": "diff", "path": str(outside), "oldText": "a", "newText": "b"}],
        },
    )
    decision2, asked2 = _ask(approvals, second, answer="allow")

    assert asked2 is True
    assert decision2.behavior == "allow"
    requests = [line["permission"] for line in lines if line["type"] == "permission_request"]
    assert len(requests) == 2
    assert all(option["kind"] != "allow_always" for option in requests[1]["options"])


def test_always_scope_sees_a_path_only_in_the_diff(tmp_path: Path) -> None:
    inside = tmp_path / "a.py"
    outside = tmp_path.parent / "outside" / "a.py"
    call = {
        "kind": "edit",
        "locations": [{"path": str(inside)}],
        "content": [{"type": "diff", "path": str(outside), "oldText": "a", "newText": "b"}],
    }
    tool_input = {"file_path": str(inside), "old_string": "a", "new_string": "b"}

    assert always_scope("Edit", call, tool_input, tmp_path) is None
