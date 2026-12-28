"""Two connections of one harness (Claude Code), created through the API, run on the fake agent."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, TOKEN, events, wait_until
from test_manager_acp import create_session, send, turn_ends

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.facts import FactsCache
from chassis.connections.service import ConnectionService
from chassis.core.config import Settings
from chassis.engines.harnesses import Harness, HarnessTable

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
ENDPOINT = "https://gateway.example.test/anthropic"


@pytest.fixture()
def table() -> HarnessTable:
    """Claude Code's row, with the fake agent where ``npx claude-agent-acp`` would be."""
    return HarnessTable(
        [
            Harness(
                id="claude-code",
                label="Claude Code",
                command=sys.executable,
                args=(str(FAKE_AGENT),),
                profile="claude",
                supports_endpoint=True,
                config_dir_env="CLAUDE_CONFIG_DIR",
                resume_command="cd {cwd} && claude --resume {id}",
            ),
            Harness(id="opencode", label="OpenCode", command="opencode", args=("acp",)),
        ]
    )


@pytest.fixture()
def client(
    tmp_path: Path, table: HarnessTable, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    binary = tmp_path / "claude"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.delenv("CLAUDE_CODE_EXECUTABLE", raising=False)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    root = tmp_path / "project"
    meta_dir = root / "demo-notes"
    meta_dir.mkdir(parents=True)
    (meta_dir / "chassis.toml").write_text(
        'name = "chassis"\n\n[project]\nid = "test-acp-0001"\n', encoding="utf-8", newline="\n"
    )
    settings = Settings(
        root=root,
        port=8766,
        token=TOKEN,
        meta_dir=meta_dir,
        state_dir=root / ".chassis",
        connections_file=tmp_path / "connections.toml",
    )
    catalog = ConnectionCatalog(settings.connections_file, harnesses=table)
    app = create_app(settings, catalog=catalog)

    # The probe would start a real agent: the catalog's facts and the child are faked.
    catalog._facts = FactsCache(runner=lambda request: {"ok": False})  # noqa: SLF001
    app.state.connection_service = ConnectionService(
        catalog, child=lambda action, payload: {"ok": False}
    )
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


def save(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/api/connections", json={"new_connection": True, **body})
    assert response.status_code == 200, response.text
    return response.json()


def agent_says(client: TestClient, session_id: str, prompt: str) -> str:
    send(client, session_id, prompt)
    turn_ends(client, session_id)
    texts = [
        (event.get("update") or {}).get("content", {}).get("text", "")
        for event in events(client, session_id)
        if (event.get("update") or {}).get("sessionUpdate") == "agent_message_chunk"
    ]
    return texts[-1]


def test_the_endpoint_variables_reach_only_the_connection_that_has_an_endpoint(
    client: TestClient,
) -> None:
    gateway = save(
        client,
        id="gateway",
        label="Gateway",
        harness="claude-code",
        endpoint=ENDPOINT,
        models=["gw-model"],
        key="sk-gateway-123",
        secret={"keyring": "gateway"},
    )
    plain = save(
        client,
        id="claude-work",
        label="Claude work",
        harness="claude-code",
        models=["opus"],
        config_dir="/home/me/.claude-work",
    )
    assert gateway["harness"] == "claude-code" and gateway["endpoint"] == ENDPOINT
    assert gateway["secret_source"] == "keyring"
    assert plain["endpoint"] is None and plain["config_dir"] == "/home/me/.claude-work"

    on_gateway = create_session(client, connection="gateway", model="gw-model")
    assert agent_says(client, on_gateway["run_id"], "endpoint-env") == (
        f"endpoint={ENDPOINT} model=gw-model config="
    )
    on_plain = create_session(client, connection="claude-work", model="opus")
    assert agent_says(client, on_plain["run_id"], "endpoint-env") == (
        "endpoint= model= config=/home/me/.claude-work"
    )
    for run_id in (on_gateway["run_id"], on_plain["run_id"]):
        client.post(f"/api/sessions/{run_id}/close")


def test_a_connection_with_an_endpoint_has_no_resume_command(client: TestClient) -> None:
    save(
        client,
        id="gateway",
        harness="claude-code",
        endpoint=ENDPOINT,
        models=["m"],
        key="k",
        secret={"keyring": "gateway"},
    )
    save(client, id="claude-work", harness="claude-code", models=["opus"])

    gateway = create_session(client, connection="gateway", model="m")
    plain = create_session(client, connection="claude-work", model="opus")
    for run in (gateway, plain):
        send(client, run["run_id"], "hello")
        turn_ends(client, run["run_id"])

    def fetch(run_id: str) -> dict[str, Any]:
        return client.get(f"/api/runs/{run_id}").json()

    assert fetch(gateway["run_id"])["resume_command"] is None
    plain_run = wait_until(lambda: fetch(plain["run_id"])["resume_command"])
    assert plain_run.endswith("claude --resume fake-acp-session")
    assert fetch(plain["run_id"])["harness"] == "claude-code"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"harness": "opencode", "endpoint": ENDPOINT, "models": ["a/b"]}, "another API endpoint"),
        ({"harness": "opencode", "models": ["a/b"], "key": "sk-1"}, "keys are not supported"),
        (
            {"harness": "opencode", "models": ["a/b"], "secret": {"command": "pass show x"}},
            "keys are not supported",
        ),
        ({"harness": "no-such-harness", "models": ["a"]}, "unknown harness"),
    ],
)
def test_a_save_the_harness_cannot_take_is_refused(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    response = client.post("/api/connections", json={"id": "nope", "new_connection": True, **body})

    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert "nope" not in [row["id"] for row in client.get("/api/connections").json()]
