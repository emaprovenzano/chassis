"""ACP sessions with the chassis tools over MCP HTTP (fake agent, live loopback server)."""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
TOKEN = "mcp-http-test-token"
WAIT_S = 20.0


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def connections_toml(log: Path) -> str:
    command = json.dumps(sys.executable)
    args = json.dumps(str(FAKE_AGENT))
    return f"""
[connections.fake-acp]
label = "Fake ACP"
harness = "custom-acp"
executable = {command}
args = [{args}]
models = ["fake-model-1"]
default_model = "fake-model-1"
env = {{ CHASSIS_FAKE_ACP_LOG = {json.dumps(str(log))} }}
"""


@dataclass
class Live:
    app: Any
    client: httpx.Client
    settings: Settings
    fake_log: Path

    def post(self, path: str, body: Any = None) -> httpx.Response:
        return self.client.post(f"{path}", json=body or {})

    def get(self, path: str) -> httpx.Response:
        return self.client.get(f"{path}")


@pytest.fixture()
def fake_log(tmp_path: Path) -> Path:
    return tmp_path / "fake-acp.log"


@pytest.fixture()
def live(tmp_path: Path, fake_log: Path) -> Iterator[Live]:
    root = tmp_path / "project"
    meta_dir = root / "demo-notes"
    (meta_dir / "memory").mkdir(parents=True)
    (meta_dir / "chassis.toml").write_text(
        'name = "chassis"\n\n[project]\nid = "test-acp-0003"\n', encoding="utf-8", newline="\n"
    )
    (meta_dir / "memory" / "project.md").write_text(
        "---\nname: project\n---\n- a fact [stated]\n", encoding="utf-8", newline="\n"
    )
    connections_file = tmp_path / "connections.toml"
    connections_file.write_text(connections_toml(fake_log), encoding="utf-8", newline="\n")
    port = free_port()
    settings = Settings(
        root=root,
        port=port,
        token=TOKEN,
        meta_dir=meta_dir,
        state_dir=root / ".chassis",
        connections_file=connections_file,
    )
    app = create_app(settings, catalog=ConnectionCatalog(settings.connections_file))
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{port}", headers={"x-chassis-token": TOKEN}, timeout=30
    )
    try:
        yield Live(app=app, client=client, settings=settings, fake_log=fake_log)
    finally:
        client.close()
        server.should_exit = True
        thread.join(timeout=5)


def create_session(live: Live, **body: Any) -> dict[str, Any]:
    response = live.post("/api/sessions", {"connection": "fake-acp", **body})
    assert response.status_code == 200, response.text
    return response.json()


def events(live: Live, session_id: str) -> list[dict[str, Any]]:
    response = live.get(f"/api/runs/{session_id}/events")
    assert response.status_code == 200, response.text
    return response.json()


def wait_turn_end(live: Live, session_id: str, count: int = 1) -> None:
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        if len([e for e in events(live, session_id) if e["type"] == "turn_end"]) >= count:
            return
        time.sleep(0.1)
    raise AssertionError(f"{count} turn(s) did not end")


def session_new_params(log: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for line in log.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        message = entry.get("recv") or {}
        if message.get("method") in ("session/new", "session/resume", "session/load"):
            found.append(message.get("params") or {})
    return found


def mcp_servers(log: Path, index: int = -1) -> list[dict[str, Any]]:
    params = session_new_params(log)
    assert params, "the agent never saw session setup"
    return list(params[index].get("mcpServers") or [])


def http_entry(log: Path, index: int = -1) -> dict[str, Any]:
    return next(item for item in mcp_servers(log, index) if item.get("name") == "chassis")


def test_a_reasoning_session_gets_the_tools_over_http(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_ACP_MCP_HTTP", "1")
    monkeypatch.setenv("FAKE_ACP_TOOL_ARG", "project.md")
    session = create_session(live, kind="reasoning")
    assert session["chassis_tools"] is True

    entry = http_entry(live.fake_log)
    assert entry["type"] == "http"
    assert entry["url"].startswith(f"http://127.0.0.1:{live.settings.port}/mcp/")
    token = next(item for item in entry["headers"] if item["name"] == "Authorization")[
        "value"
    ].removeprefix("Bearer ")
    assert token

    live.post(f"/api/sessions/{session['run_id']}/messages", {"text": "mcp:mem_read"})
    wait_turn_end(live, session["run_id"])
    texts = [
        (event.get("update") or {}).get("content", {}).get("text", "")
        for event in events(live, session["run_id"])
        if (event.get("update") or {}).get("sessionUpdate") == "agent_message_chunk"
    ]
    assert any("a fact" in text for text in texts), texts

    run_log = live.settings.runs_dir / f"{session['run_id']}.jsonl"
    assert token not in run_log.read_text(encoding="utf-8")
    live.post(f"/api/sessions/{session['run_id']}/close")


def test_an_agent_without_http_mcp_keeps_the_notice(live: Live) -> None:
    session = create_session(live, kind="reasoning")
    assert session["chassis_tools"] is False
    notices = [
        (event.get("update") or {}).get("title")
        for event in events(live, session["run_id"])
        if (event.get("update") or {}).get("sessionUpdate") == "notice"
    ]
    assert any("chassis tools" in (title or "") for title in notices)
    assert not any(item.get("name") == "chassis" for item in mcp_servers(live.fake_log))
    live.post(f"/api/sessions/{session['run_id']}/close")


def test_a_reopened_session_gets_a_fresh_token(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_ACP_MCP_HTTP", "1")
    monkeypatch.setenv("FAKE_ACP_RESUME", "1")
    session = create_session(live, kind="reasoning")
    first = http_entry(live.fake_log)["headers"][0]["value"]
    live.post(f"/api/sessions/{session['run_id']}/close")

    reopened = live.post(f"/api/sessions/{session['run_id']}/reopen")
    assert reopened.status_code == 200, reopened.text
    second = http_entry(live.fake_log)["headers"][0]["value"]
    assert second != first
    store = live.app.state.mcp.tokens
    assert store.resolve(first.removeprefix("Bearer ")) is None
    assert store.resolve(second.removeprefix("Bearer ")) is not None
    live.post(f"/api/sessions/{session['run_id']}/close")


def test_the_http_server_replaces_the_stdio_memory_server(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_ACP_MCP_HTTP", "1")
    session = create_session(live, kind="reasoning")
    names = {item.get("name") for item in mcp_servers(live.fake_log)}
    assert "chassis" in names and "chassis-mem" not in names
    live.post(f"/api/sessions/{session['run_id']}/close")


def test_without_http_no_tool_server_is_handed_over(live: Live) -> None:
    session = create_session(live, kind="reasoning")
    names = {item.get("name") for item in mcp_servers(live.fake_log)}
    assert names == set()
    live.post(f"/api/sessions/{session['run_id']}/close")
