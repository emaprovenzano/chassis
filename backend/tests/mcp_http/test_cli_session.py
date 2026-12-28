"""The shell CLI inside a session goes through the server with the session's rules."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest
from test_http import Endpoint, endpoint  # noqa: F401 - the fixture

from chassis import cli
from chassis.mcp_http import McpHttpApp, McpTokenStore
from chassis.tools.registry import CLI_KIND_ENV, CLI_TOKEN_ENV, CLI_URL_ENV


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


def session(
    endpoint: Endpoint,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    session_id: str,
    kind: str,
) -> None:
    """Put a session's CLI env in place, as chassis does when it launches one."""
    token = endpoint.issue(session_id, kind)
    monkeypatch.setenv(CLI_URL_ENV, endpoint.url + "cli")
    monkeypatch.setenv(CLI_TOKEN_ENV, token)
    monkeypatch.setenv(CLI_KIND_ENV, kind)


def test_a_reasoning_session_writes_through_the_server_with_its_provenance(
    endpoint: Endpoint,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git(endpoint.meta, "init", "-q")
    git(endpoint.meta, "add", "-A")
    git(endpoint.meta, "commit", "-qm", "init")
    session(endpoint, monkeypatch, "S-7", "reasoning")
    code = cli.main(["mem", "write", "topics/by-cli.md", "- By cli [stated]"])
    assert code == 0
    assert "By cli" in (endpoint.meta / "memory" / "topics" / "by-cli.md").read_text(
        encoding="utf-8"
    )
    body = git(endpoint.meta, "log", "-1", "--format=%b")
    assert "Chassis-Session: S-7" in body and "Chassis-Kind: reasoning" in body
    assert "external/cli" not in body


def test_a_worker_reads_but_the_server_refuses_its_write(
    endpoint: Endpoint,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    session(endpoint, monkeypatch, "W-1", "worker")
    assert cli.main(["mem", "list"]) == 0
    assert "project.md" in capsys.readouterr().out
    assert cli.main(["mem", "write", "topics/x.md", "- x [stated]"]) == 1
    assert "tool_not_available" in capsys.readouterr().err
    assert not (endpoint.meta / "memory" / "topics").exists()
    assert cli.main(["mem", "note", "a worker note"]) == 1
    assert "tool_not_available" in capsys.readouterr().err


def test_a_revoked_token_is_an_error_not_a_local_write(
    endpoint: Endpoint,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    session(endpoint, monkeypatch, "S-8", "reasoning")
    endpoint.mcp.forget("S-8")
    assert cli.main(["mem", "list", "--root", str(endpoint.root)]) == 1
    assert "401" in capsys.readouterr().err


def test_the_401_is_sent_only_after_the_body_was_read() -> None:
    """Closing on unread data resets the connection: on Windows the CLI then lost the 401."""
    body = [
        {"type": "http.request", "body": b"a", "more_body": True},
        {"type": "http.request", "body": b"b", "more_body": False},
    ]
    sent: list[tuple[int | None, int]] = []

    async def receive() -> dict:
        return body.pop(0)

    async def send(message: dict) -> None:
        sent.append((message.get("status"), len(body)))

    scope = {"type": "http", "method": "POST", "path": "/mcp/cli", "headers": []}
    asyncio.run(McpHttpApp(McpTokenStore())(scope, receive, send))
    assert sent[0] == (401, 0)
