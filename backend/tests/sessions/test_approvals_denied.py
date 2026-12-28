"""A denied permission records what the user denied."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from chassis.engines.base import PermissionDecision, PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.approvals import Approvals


async def _noop() -> None:
    return None


def _approvals(tmp_path: Path, seen: list[str], redactor: Redactor | None = None) -> Approvals:
    return Approvals(
        session_id="s",
        redactor=redactor or Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: False,
        mode=lambda: "default",
        on_denied=seen.append,
    )


def _decide(
    approvals: Approvals, tool_name: str, tool_input: dict[str, Any], kind: str | None
) -> PermissionDecision:
    call: dict[str, Any] | None = (
        {"name": tool_name, "kind": kind, "rawInput": tool_input} if kind else None
    )
    request = PermissionRequest(
        tool_name=tool_name, tool_input=tool_input, tool_use_id="t1", tool_call=call
    )

    async def scenario() -> PermissionDecision:
        task = asyncio.create_task(approvals.on_permission(request))
        for _ in range(1000):
            if approvals.pending() or task.done():
                break
            await asyncio.sleep(0)
        await approvals.resolve(approvals.pending()[0].approval_id, "deny", None)
        return await task

    return asyncio.run(scenario())


def test_a_denied_command_records_the_collapsed_command(tmp_path: Path) -> None:
    seen: list[str] = []
    _decide(_approvals(tmp_path, seen), "Bash", {"command": "rm   -rf\n /tmp/x"}, "execute")
    assert seen == ["rm -rf /tmp/x"]


def test_a_denied_edit_records_the_path(tmp_path: Path) -> None:
    seen: list[str] = []
    _decide(_approvals(tmp_path, seen), "Write", {"file_path": "/tmp/a.py"}, "edit")
    assert seen == ["/tmp/a.py"]


def test_a_denied_request_without_command_or_path_records_the_tool_name(
    tmp_path: Path,
) -> None:
    seen: list[str] = []
    _decide(_approvals(tmp_path, seen), "WebFetch", {"url": "https://example.com"}, "fetch")
    assert seen == ["WebFetch"]


def test_the_reference_is_cut_at_120_characters(tmp_path: Path) -> None:
    seen: list[str] = []
    _decide(_approvals(tmp_path, seen), "Bash", {"command": "x" * 200}, "execute")
    assert seen == ["x" * 120]


def test_a_denied_command_is_redacted_before_it_is_recorded(tmp_path: Path) -> None:
    seen: list[str] = []
    secret = "sk-verysecret-0123456789"
    _decide(
        _approvals(tmp_path, seen, Redactor([secret])),
        "Bash",
        {"command": f"echo {secret}"},
        "execute",
    )
    assert seen == ["echo ***"]
    assert secret not in seen[0]
