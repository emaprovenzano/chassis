"""ACP sessions through the manager and the HTTP API, on the fake agent."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, TOKEN, WS_BASE_URL, events, wait_status, wait_until

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
SECRET = "fake-acp-secret-value-0123456789"
PORT = 8766


def connections_toml(log: Path) -> str:
    command = json.dumps(sys.executable)
    args = json.dumps(str(FAKE_AGENT))
    return f"""
[connections.fake-acp]
label = "Fake ACP"
harness = "custom-acp"
executable = {command}
args = [{args}]
models = ["fake-model-1", "fake-model-2"]
env = {{ CHASSIS_FAKE_ACP_LOG = {json.dumps(str(log))}, FAKE_ACP_RESUME = "1" }}
secret = {{ FAKE_ACP_KEY = "FAKE_TEST_KEY" }}

[connections.bare]
label = "Bare agent"
harness = "custom-acp"
executable = {command}
args = [{args}]
models = []
env = {{ CHASSIS_FAKE_ACP_LOG = {json.dumps(str(log))} }}

[connections.effort]
label = "Effort agent"
harness = "custom-acp"
executable = {command}
args = [{args}]
models = ["fake-model-1", "fake-model-2"]

[connections.effort.env]
CHASSIS_FAKE_ACP_LOG = {json.dumps(str(log))}
FAKE_ACP_NO_EFFORT = "1"
FAKE_ACP_EFFORT_ON_MODEL = "1"

[connections.effort.config_options]
effort = "high"
"""


@pytest.fixture()
def fake_log(tmp_path: Path) -> Path:
    return tmp_path / "fake-acp.log"


@pytest.fixture()
def settings(tmp_path: Path, fake_log: Path) -> Settings:
    root = tmp_path / "project"
    meta_dir = root / "demo-notes"
    meta_dir.mkdir(parents=True)
    (meta_dir / "chassis.toml").write_text(
        'name = "chassis"\n\n[project]\nid = "test-acp-0002"\n', encoding="utf-8", newline="\n"
    )
    connections_file = tmp_path / "connections.toml"
    connections_file.write_text(connections_toml(fake_log), encoding="utf-8", newline="\n")
    key_file = tmp_path / ".keys"
    key_file.write_text(f"export FAKE_TEST_KEY={SECRET}\n", encoding="utf-8", newline="\n")
    return Settings(
        root=root,
        port=PORT,
        token=TOKEN,
        meta_dir=meta_dir,
        state_dir=root / ".chassis",
        connections_file=connections_file,
    )


@pytest.fixture()
def catalog(settings: Settings) -> ConnectionCatalog:
    return ConnectionCatalog(settings.connections_file)


@pytest.fixture()
def client(settings: Settings, catalog: ConnectionCatalog) -> Iterator[TestClient]:
    app = create_app(settings, catalog=catalog)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


def create_session(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/api/sessions", json={"connection": "fake-acp", **body})
    assert response.status_code == 200, response.text
    return response.json()


def send(client: TestClient, session_id: str, text: str) -> None:
    response = client.post(f"/api/sessions/{session_id}/messages", json={"text": text})
    assert response.status_code == 202, response.text


def turn_ends(client: TestClient, session_id: str, count: int = 1) -> list[dict[str, Any]]:
    return wait_until(
        lambda: (
            found
            if len(found := [e for e in events(client, session_id) if e["type"] == "turn_end"])
            >= count
            else None
        ),
        message=f"{count} turn(s) did not end",
    )


def records(log: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def call_params(log: Path, method: str) -> list[dict[str, Any]]:
    return [
        entry["recv"].get("params") or {}
        for entry in records(log)
        if entry.get("recv", {}).get("method") == method
    ]


def client_answers(log: Path, method: str) -> list[dict[str, Any]]:
    return [entry for entry in records(log) if entry.get("client_response") == method]


def test_an_error_answer_to_a_prompt_leaves_the_session_idle_and_usable(
    client: TestClient,
) -> None:
    session_id = create_session(client, kind="worker")["run_id"]
    send(client, session_id, "hello")
    turn_ends(client, session_id)

    # A later turn: an error answer to the first one leaves no session at all.
    send(client, session_id, "error:You've hit your 5-hour limit")
    ended = turn_ends(client, session_id, 2)
    assert [event["turn"]["stopReason"] for event in ended] == ["end_turn", "refusal"]
    turn = ended[1]["turn"]
    assert turn["is_error"] is True
    assert turn["text"] == "You've hit your 5-hour limit"
    assert wait_status(client, session_id, "idle")["status"] == "idle"

    send(client, session_id, "hello")  # not a 409: the session is still there
    assert [e["turn"]["stopReason"] for e in turn_ends(client, session_id, 3)] == [
        "end_turn",
        "refusal",
        "end_turn",
    ]


def test_a_first_turn_error_answer_leaves_no_session(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client, kind="worker")["run_id"]

    response = client.post(
        f"/api/sessions/{session_id}/messages", json={"text": "error:Insufficient balance"}
    )

    assert response.status_code == 502, response.text
    # The code the UI translates; the agent's own words stay in the body and the log.
    detail = response.json()["detail"]
    assert detail["code"] == "first_turn_failed"
    assert detail["message"] == "Insufficient balance"
    assert detail["params"] == {
        "connection": "Fake ACP",
        "model": "fake-model-1",
    }
    assert client.get(f"/api/runs/{session_id}").status_code == 404
    assert not (settings.runs_dir / f"{session_id}.meta.json").exists()
    assert not (settings.runs_dir.parent / "trash" / session_id).exists()


def test_a_session_streams_acp_events_and_reads_them_back(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    assert session["engine_session_id"] == "fake-acp-session"
    assert session["connection"] == "fake-acp"
    assert session["model"] == "fake-model-1"

    send(client, session_id, "hello")
    turn_ends(client, session_id)

    found = events(client, session_id)
    assert all(event["source"] == "acp" for event in found)
    kinds = [
        event["update"]["sessionUpdate"]
        for event in found
        if event["type"] == "update" and event["update"]
    ]
    # The agent does not advertise MCP over HTTP, so the engine warns before the turn.
    assert kinds[0] == "notice"
    assert "chassis tools" in (found[0]["update"] or {}).get("title", "")
    assert kinds[1:] == [
        "user_message_chunk",
        "tool_call",
        "agent_message_chunk",
        "tool_call_update",
        "plan",
        "usage_update",
        "notice",
    ]
    turn = [event for event in found if event["type"] == "turn_end"][0]
    assert turn["turn"]["stopReason"] == "end_turn"

    summary = client.get(f"/api/runs/{session_id}").json()
    assert summary["cost_usd"] == pytest.approx(0.0123)
    assert summary["context_tokens"] == 1200
    assert summary["context_window"] == 200000
    assert summary["effective_status"] == "idle"

    client.post(f"/api/sessions/{session_id}/close")


def test_every_logged_acp_payload_matches_the_pinned_schema(
    client: TestClient, settings: Settings, fake_log: Path, schema_validator
) -> None:
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    send(client, session_id, "hello")
    turn_ends(client, session_id)
    send(client, session_id, "permission")
    approvals = wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )
    client.post(
        f"/api/sessions/{session_id}/approvals/{approvals[0]['approval_id']}",
        json={"decision": "allow"},
    )
    turn_ends(client, session_id, 2)

    check_update = schema_validator("SessionUpdate")
    check_call = schema_validator("ToolCallUpdate")
    check_option = schema_validator("PermissionOption")
    check_outcome = schema_validator("RequestPermissionOutcome")
    check_stop = schema_validator("StopReason")
    lines = [
        json.loads(line)
        for line in (settings.runs_dir / f"{session_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert lines and all(line["source"] == "acp" for line in lines)
    for event in lines:
        if event["type"] == "update":
            check_update.validate(event["update"])
        elif event["type"] == "permission_request":
            check_call.validate(event["permission"]["toolCall"])
            for option in event["permission"]["options"]:
                check_option.validate(option)
        elif event["type"] == "permission_resolved":
            check_outcome.validate(event["permission"]["outcome"])
        elif event["type"] == "turn_end":
            check_stop.validate(event["turn"]["stopReason"])

    client.post(f"/api/sessions/{session_id}/close")


def test_an_approval_uses_the_offered_options_and_remembers_always_allow(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    send(client, session_id, "permission")

    approvals = wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )
    request_events = [
        event for event in events(client, session_id) if event["type"] == "permission_request"
    ]
    assert len(request_events) == 1
    permission = request_events[0]["permission"]
    assert [option["optionId"] for option in permission["options"]] == [
        "opt-allow",
        "opt-always",
        "opt-reject",
    ]
    assert permission["toolCall"]["rawInput"] == {"command": "pytest -q"}
    assert request_events[0]["source"] == "acp"

    response = client.post(
        f"/api/sessions/{session_id}/approvals/{approvals[0]['approval_id']}",
        json={"decision": "allow_always"},
    )
    assert response.status_code == 200
    turn_ends(client, session_id)

    resolved = [
        event for event in events(client, session_id) if event["type"] == "permission_resolved"
    ]
    assert resolved[0]["permission"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }
    answers = client_answers(fake_log, "session/request_permission")
    assert answers[0]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }

    # "Always allow" is remembered: the same tool asks no more, and the agent gets an allow.
    send(client, session_id, "permission")
    turn_ends(client, session_id, 2)
    assert client.get(f"/api/sessions/{session_id}/approvals").json() == []
    answers = client_answers(fake_log, "session/request_permission")
    assert len(answers) == 2
    assert answers[1]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }

    client.post(f"/api/sessions/{session_id}/close")


def test_chassis_adds_its_always_option_when_the_agent_offers_none(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    """claude-agent-acp offers only once/reject; the card still offers "always" (fix round)."""
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    send(client, session_id, "permission-once")

    approvals = wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )
    request = next(
        event["permission"]
        for event in events(client, session_id)
        if event["type"] == "permission_request"
    )
    assert [option["kind"] for option in request["options"]] == [
        "allow_once",
        "reject_once",
        "allow_always",
    ]
    assert request["alwaysScope"] == {"kind": "command", "value": "pytest -q"}

    client.post(
        f"/api/sessions/{session_id}/approvals/{approvals[0]['approval_id']}",
        json={"decision": "allow_always"},
    )
    turn_ends(client, session_id)
    answers = client_answers(fake_log, "session/request_permission")
    assert answers[0]["result"]["outcome"] == {"outcome": "selected", "optionId": "opt-allow"}

    send(client, session_id, "permission-once")
    turn_ends(client, session_id, 2)
    assert client.get(f"/api/sessions/{session_id}/approvals").json() == []
    answers = client_answers(fake_log, "session/request_permission")
    assert len(answers) == 2
    assert answers[1]["result"]["outcome"] == {"outcome": "selected", "optionId": "opt-allow"}

    client.post(f"/api/sessions/{session_id}/close")


def test_a_denied_approval_selects_the_offered_reject(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    send(client, session_id, "permission")
    approvals = wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )
    client.post(
        f"/api/sessions/{session_id}/approvals/{approvals[0]['approval_id']}",
        json={"decision": "deny", "message": "not now"},
    )
    turn_ends(client, session_id)
    answers = client_answers(fake_log, "session/request_permission")
    assert answers[0]["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-reject",
    }
    client.post(f"/api/sessions/{session_id}/close")


def test_interrupt_cancels_the_turn_and_drops_the_pending_approval(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    session = create_session(client, kind="worker")
    session_id = session["run_id"]
    send(client, session_id, "permission")
    wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )
    response = client.post(f"/api/sessions/{session_id}/interrupt")
    assert response.status_code == 202
    turn_ends(client, session_id)
    wait_status(client, session_id, "idle")
    assert client.get(f"/api/sessions/{session_id}/approvals").json() == []
    answers = client_answers(fake_log, "session/request_permission")
    assert answers[0]["result"]["outcome"] == {"outcome": "cancelled"}
    client.post(f"/api/sessions/{session_id}/close")


def test_an_acp_session_resumes_after_a_restart(
    settings: Settings, catalog: ConnectionCatalog, fake_log: Path
) -> None:
    app = create_app(settings, catalog=catalog)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as first:
        session = create_session(first, kind="worker")
        session_id = session["run_id"]
        send(first, session_id, "hello")
        turn_ends(first, session_id)
        assert first.post(f"/api/sessions/{session_id}/close").status_code == 200

    restarted = create_app(settings, catalog=catalog)
    with TestClient(restarted, headers=AUTH, base_url=BASE_URL) as second:
        response = second.post(f"/api/sessions/{session_id}/reopen", json={})
        assert response.status_code == 200, response.text
        assert response.json()["engine_session_id"] == "fake-acp-session"
        send(second, session_id, "hello")
        turn_ends(second, session_id, 2)
        second.post(f"/api/sessions/{session_id}/close")

    assert "session/resume" in [
        entry["recv"]["method"] for entry in records(fake_log) if "recv" in entry
    ]


def test_the_harnesses_endpoint_lists_the_table(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "chassis.engines.harnesses.shutil.which",
        lambda command, path=None: "/usr/bin/opencode" if command == "opencode" else None,
    )
    rows = client.get("/api/harnesses").json()

    assert rows[0]["id"] == "opencode"
    by_id = {row["id"]: row for row in rows}
    assert by_id["opencode"]["verified"] is True
    assert by_id["opencode"]["installed"] is True
    assert by_id["opencode"]["docs"] == "https://opencode.ai/docs/acp/"
    assert by_id["kimi"]["installed"] is False
    assert by_id["kimi"]["missing"] == ["kimi"]
    assert by_id["kimi"]["docs"]
    assert by_id["codex"]["via"] == "npm"
    assert "codex-acp" not in by_id


def test_an_acp_connection_without_models_uses_the_agent_default(
    client: TestClient,
) -> None:
    session = create_session(client, connection="bare", kind="worker")

    assert session["model"] == ""
    assert session["engine_session_id"] == "fake-acp-session"
    client.post(f"/api/sessions/{session['run_id']}/close")


def test_the_app_wires_the_packaged_harness_table_into_the_engine(
    client: TestClient,
) -> None:
    manager = client.app.state.session_manager
    engine = manager._launcher.engine

    assert engine._harnesses.find("opencode") is not None


def test_the_effort_applied_to_the_agent_is_visible_in_the_run(
    client: TestClient, fake_log: Path
) -> None:
    # the user picks the model every session: this agent offers effort on this one
    session = create_session(client, connection="effort", model="fake-model-2", kind="worker")
    run_id = session["run_id"]

    summary = client.get(f"/api/runs/{run_id}").json()
    assert summary["config_options"] == {"effort": "high"}
    calls = call_params(fake_log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model", "effort"]
    assert calls[1]["value"] == "high"

    client.post(f"/api/sessions/{run_id}/close")


def test_a_reasoning_session_starts_on_an_acp_connection(
    client: TestClient, fake_log: Path
) -> None:
    response = client.post("/api/sessions", json={"connection": "fake-acp", "kind": "reasoning"})
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["session_kind"] == "reasoning"
    assert summary["tier"] == "orchestrator"
    notices = [
        event["update"]
        for event in events(client, summary["run_id"])
        if event["type"] == "update" and event["update"].get("sessionUpdate") == "notice"
    ]
    assert notices and notices[0]["severity"] == "warning"
    assert "chassis tools" in notices[0]["title"]
    # The agent got no chassis tools: an ACP orchestrator has memory only.
    servers = call_params(fake_log, "session/new")[0]["mcpServers"]
    assert all(server.get("name") != "chassis" for server in servers)
    client.post(f"/api/sessions/{summary['run_id']}/close")


def test_the_socket_sequence_of_an_acp_approval_round(
    client: TestClient, settings: Settings, fake_log: Path
) -> None:
    """Characterization: card, waiting status, resolution, back to idle, in that order."""
    session_id = create_session(client, kind="worker")["run_id"]

    def shape(message: dict[str, Any]) -> tuple[Any, ...]:
        if message["type"] == "events":
            return ("events", tuple(event["type"] for event in message["events"]))
        if message["type"] == "summary":
            return ("summary", message["summary"]["effective_status"])
        return (message["type"],)

    with client.websocket_connect(f"{WS_BASE_URL}/ws/sessions/{session_id}") as websocket:
        websocket.receive_json()  # snapshot
        send(client, session_id, "permission")
        seen: list[tuple[Any, ...]] = []
        for _ in range(40):
            seen.append(shape(websocket.receive_json()))
            # The waiting summary is computed in a thread and may land after the card; the user
            # answers only once they have seen both, or the answer could overtake it (Windows).
            if ("approval",) in seen and ("summary", "waiting_approval") in seen:
                break
        approval_id = wait_until(
            lambda: (client.get(f"/api/sessions/{session_id}/approvals").json() or [{}])[0].get(
                "approval_id"
            ),
            message="no approval",
        )
        client.post(
            f"/api/sessions/{session_id}/approvals/{approval_id}",
            json={"decision": "allow"},
        )
        after = len(seen)
        for _ in range(40):
            seen.append(shape(websocket.receive_json()))
            if ("summary", "idle") in seen[after:]:
                break

    sequence = [item for item in seen if item[0] != "delta"]
    card = sequence.index(("approval",))
    waiting = sequence.index(("summary", "waiting_approval"))
    resolved = next(
        i
        for i, item in enumerate(sequence)
        if item[0] == "events" and "permission_resolved" in item[1]
    )
    assert max(card, waiting) < resolved < sequence.index(("summary", "idle"), card)
    client.post(f"/api/sessions/{session_id}/close")
