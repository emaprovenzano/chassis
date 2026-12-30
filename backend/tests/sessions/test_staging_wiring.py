"""Orchestrator wiring of chassis-mem and the staging API."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, create_session

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.engines.base import PermissionRequest
from chassis.runs.redact import Redactor
from chassis.sessions.approvals import CHASSIS_AUTO_ALLOWED, Approvals

PROMPT = "---\nname: orchestrator\ndescription: test\n---\nYou are the orchestrator.\n"


@pytest.fixture()
def client(settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine) -> TestClient:
    prompts = settings.meta_dir / "prompts"
    prompts.mkdir()
    (prompts / "orchestrator.md").write_text(PROMPT, encoding="utf-8", newline="\n")
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as c:
        yield c


def test_orchestrator_gets_the_one_http_tool_server(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    summary = create_session(client, connection=None, kind="reasoning")
    config = fake_engine.start_calls[-1]
    assert set(config.mcp_servers) == {"chassis"}
    server = config.mcp_servers["chassis"]
    assert server["type"] == "http" and server["url"].endswith("/mcp/")
    token = server["headers"]["Authorization"].removeprefix("Bearer ")
    assert client.app.state.mcp.tokens.resolve(token) == summary["run_id"]
    # the stdio copy `chassis init` wrote into .mcp.json / opencode.json must not load too
    assert config.disabled_mcp == ("chassis-mem",)


def test_a_worker_gets_the_same_one_server(client: TestClient, fake_engine: FakeEngine) -> None:
    create_session(client, connection=None, kind="worker")
    config = fake_engine.start_calls[-1]
    assert set(config.mcp_servers) == {"chassis"}
    assert config.disabled_mcp == ("chassis-mem",)


def test_each_kind_is_served_its_own_tool_list(client: TestClient) -> None:
    from chassis.tools.registry import (
        CHANNEL_TOOLS,
        CHECKPOINT_TOOLS,
        CLOSE_TOOLS,
        MEM_TOOLS,
        QUESTION_TOOLS,
        REPORT_TOOLS,
        TITLE_TOOLS,
        WORKER_TOOLS,
    )

    mcp = client.app.state.mcp
    reasoning = create_session(client, connection=None, kind="reasoning")["run_id"]
    worker = create_session(client, connection=None, kind="worker")["run_id"]

    def names(session_id: str) -> set[str]:
        server = mcp._server(mcp.context(session_id).kind)
        return {tool.name for tool in asyncio.run(server.list_tools())}

    assert names(reasoning) == (
        set(MEM_TOOLS)
        | set(CHANNEL_TOOLS)
        | set(QUESTION_TOOLS)
        | set(CLOSE_TOOLS)
        | set(TITLE_TOOLS)
    )
    assert names(worker) == (
        set(WORKER_TOOLS)
        | set(CHANNEL_TOOLS)
        | set(QUESTION_TOOLS)
        | set(CHECKPOINT_TOOLS)
        | set(REPORT_TOOLS)
    )


def test_read_tools_and_note_skip_approval() -> None:
    assert "mcp__chassis__mem_note" in CHASSIS_AUTO_ALLOWED
    assert "mcp__chassis__mem_read" in CHASSIS_AUTO_ALLOWED
    assert "mcp__chassis__mem_forget" in CHASSIS_AUTO_ALLOWED


@pytest.mark.parametrize("form", ["mcp__chassis__{}", "chassis_{}"])
@pytest.mark.parametrize("name", ["mem_write", "mem_str_replace", "mem_append", "mem_forget"])
def test_every_memory_tool_skips_approval(form: str, name: str) -> None:
    assert form.format(name) in CHASSIS_AUTO_ALLOWED


@pytest.mark.parametrize("form", ["mcp__chassis__{}", "chassis_{}"])
@pytest.mark.parametrize(
    "name", ["send_message", "report_done", "close_worker", "list_sessions", "set_title"]
)
def test_channel_tools_skip_approval(form: str, name: str) -> None:
    assert form.format(name) in CHASSIS_AUTO_ALLOWED


@pytest.mark.parametrize("name", ["close_channel", "checkpoint"])
def test_close_channel_and_checkpoint_skip_approval(name: str) -> None:
    assert f"mcp__chassis__{name}" in CHASSIS_AUTO_ALLOWED
    assert f"chassis_{name}" in CHASSIS_AUTO_ALLOWED


def test_staging_api_roundtrip(client: TestClient, settings: Settings) -> None:
    url = "/api/memory/staging"
    assert client.post(url, json={"text": "likes tea"}).status_code == 200
    forget = {"text": "drop old", "kind": "forget", "target": "topics/a.md"}
    assert client.post(url, json=forget).status_code == 200
    assert client.post(url, json={"text": "key ghp_abcdefgh"}).status_code == 400
    assert (settings.state_dir / "staging.sqlite").is_file()

    notes = client.get(url).json()
    assert [n["text"] for n in notes] == ["drop old", "likes tea"]
    assert notes[0]["source"] == "api" and notes[0]["target"] == "topics/a.md"
    older = client.get(f"{url}?limit=1&before_id={notes[0]['id']}").json()
    assert [n["text"] for n in older] == ["likes tea"]
    assert client.get(f"{url}?status=flushed").json() == []
    assert client.get(f"{url}?status=bogus").status_code == 400


@pytest.mark.parametrize(
    "tool", ["mcp__chassis__report_done", "chassis_send_message", "mcp__chassis__close_worker"]
)
def test_a_channel_tool_call_is_allowed_without_a_card(tool: str) -> None:
    lines: list[dict] = []
    approvals = Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=lines.append,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=Path("/project"),
        trusted=lambda: False,
        mode=lambda: "default",
    )
    request = PermissionRequest(tool_name=tool, tool_input={"text": "x"}, tool_use_id="t1")
    decision = asyncio.run(approvals.on_permission(request))
    assert decision.behavior == "allow"
    assert not approvals.pending()


async def _noop() -> None:
    return None
