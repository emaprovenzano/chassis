"""End-to-end behaviour of the sessions API against the FakeEngine."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import (
    KEY,
    WS_BASE_URL,
    chunk_text,
    create_session,
    decide,
    events,
    send,
    tool_update_text,
    wait_event,
    wait_status,
    wait_until,
)

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.errors import ConnectionUnknown, EffortNotOffered, ModelNotOffered
from chassis.sessions.manager import SessionManager
from fake_cli import fake_cli


def approvals(client: TestClient, session_id: str) -> list[dict]:
    response = client.get(f"/api/sessions/{session_id}/approvals")
    assert response.status_code == 200, response.text
    return response.json()


def wait_approval(client: TestClient, session_id: str) -> dict:
    return wait_until(
        lambda: approvals(client, session_id) or None, message="approval not requested"
    )[0]


def jsonl(settings: Settings, session_id: str) -> list[dict]:
    path = settings.runs_dir / f"{session_id}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# -- project and connections -------------------------------------------------


def test_project_endpoint(client: TestClient) -> None:
    response = client.get("/api/project")

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "chassis"
    assert body["root"].endswith("project")
    assert body["meta_dir"].endswith("demo-notes")


def test_connections_endpoint_never_leaks_env(
    client: TestClient, catalog: ConnectionCatalog
) -> None:
    # The list is the last check's: ask once, as the server start does.
    catalog.refresh_models()
    response = client.get("/api/connections")

    assert response.status_code == 200
    body = response.text
    assert KEY not in body
    assert "ANTHROPIC_AUTH_TOKEN" not in body
    # the base URL is exposed on purpose (the edit form needs it); the env map is not
    assert "ANTHROPIC_BASE_URL" not in body
    connections = {item["id"]: item for item in response.json()}
    assert connections["deepseek"] == {
        "id": "deepseek",
        "label": "DeepSeek",
        "harness": "claude-code",
        "harness_label": "Claude Code",
        "models": ["deepseek-v4-flash"],
        "available_models": ["deepseek-v4-flash"],
        # what the agent lists now; the fixture probe answers with its own models
        "offered_models": ["deepseek-v4-flash"],
        "available": True,
        "reason": None,
        "capabilities": {
            "fork": True,
            "resume": True,
            "mcp_http": True,
            "system_prompt": False,
            "modes": ["default", "plan"],
            "permission_modes": ["default", "auto"],
            "write_guard": "policy",
            "auto_review": False,
        },
        "harness_verified": True,
        "harness_installed": connections["deepseek"]["harness_installed"],
        "docs_url": "https://github.com/agentclientprotocol/claude-agent-acp",
        "efforts": {},
        "endpoint": "https://api.deepseek.com/anthropic",
        "executable": None,
        "config_dir": None,
        # never the value, only where it comes from
        "secret_source": None,
        "secret_command": None,
        # the fixture table sets `default_model`
        "default_model": "deepseek-v4-flash",
        "default_effort": None,
        "models_stale": False,
        "model_labels": {},
        "model_sections": {},
        "login_state": "",
        "login_hint": "claude auth login",
        "commands": [],
    }
    assert connections["claude-pro"]["models"][:2] == ["claude-opus-5-5", "claude-sonnet-5-5"]


def test_a_model_the_agent_no_longer_offers_is_refused_with_a_code(client: TestClient) -> None:
    """The recap names the connection and the model; the full text is not the answer."""
    response = client.post("/api/sessions", json={"connection": "deepseek", "model": "gone-model"})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "model_not_offered"
    assert detail["params"] == {"connection": "DeepSeek", "model": "gone-model"}


def test_unknown_connection_is_rejected(client: TestClient) -> None:
    response = client.post("/api/sessions", json={"connection": "nope"})

    assert response.status_code == 400


def test_unknown_model_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/sessions",
        json={"connection": "deepseek", "model": "deepseek-v4-pro"},
    )

    assert response.status_code == 400


def test_check_choice_names_the_connections_a_session_can_use(
    manager: SessionManager, catalog: ConnectionCatalog
) -> None:
    """An unknown id is refused with the ids the caller can use instead."""
    with pytest.raises(ConnectionUnknown) as caught:
        manager.check_choice("nope", None, None)

    valid = [item.id for item in catalog.list() if item.available]
    assert valid
    assert caught.value.code == "connection_unknown"
    assert caught.value.params == {"connection": "nope"}
    assert str(caught.value) == (
        f"unknown connection: nope; use one of these ids: {', '.join(valid)}"
    )


def test_check_choice_names_the_model_ids_a_display_name_should_be(
    manager: SessionManager,
) -> None:
    """A display name is not an id: the message lists the ids."""
    with pytest.raises(ModelNotOffered) as caught:
        manager.check_choice("deepseek", "DeepSeek V4", None)

    assert caught.value.params == {"connection": "DeepSeek", "model": "DeepSeek V4"}
    assert str(caught.value).endswith("use one of these ids: deepseek-v4-flash")


def test_check_choice_refuses_an_effort_the_model_does_not_offer(
    manager: SessionManager,
) -> None:
    with pytest.raises(EffortNotOffered) as caught:
        manager.check_choice("effortful", "m-effort", "xhigh")

    assert caught.value.code == "effort_not_offered"
    assert caught.value.params == {"model": "m-effort", "effort": "xhigh"}
    assert str(caught.value) == (
        "effort xhigh is not offered by m-effort; use one of: low, medium, high"
    )


def test_check_choice_keeps_an_effort_when_no_list_is_advertised(
    manager: SessionManager,
) -> None:
    assert manager.check_choice("deepseek", None, "high") == (
        "deepseek",
        "deepseek-v4-flash",
        "high",
    )


def test_connection_choices_lists_the_ids_to_delegate_to(
    manager: SessionManager, catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent reads the connection and model ids it may use."""
    monkeypatch.setattr(
        catalog,
        "offered_models",
        lambda connection_id: ("offered-a", "offered-b") if connection_id == "deepseek" else None,
    )
    monkeypatch.setattr(catalog, "models", lambda connection_id: ("configured-model",))
    monkeypatch.setattr(catalog, "model_labels", lambda connection_id: {"offered-a": "Offered A"})
    monkeypatch.setattr(
        catalog,
        "efforts",
        lambda connection_id, model: ("low", "high") if model == "offered-a" else (),
    )

    rows = {row["id"]: row for row in manager.connection_choices(Path("/workspace"))}

    deepseek = rows["deepseek"]
    assert deepseek["label"] == "DeepSeek"
    assert [model["id"] for model in deepseek["models"]] == ["offered-a", "offered-b"]
    assert deepseek["models"][0] == {
        "id": "offered-a",
        "label": "Offered A",
        "efforts": ["low", "high"],
    }
    assert deepseek["models"][1] == {
        "id": "offered-b",
        "label": "offered-b",
        "efforts": [],
    }


def test_connection_choices_marks_a_connection_this_project_refuses(
    tmp_path: Path,
    settings: Settings,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A restricted project says which connection it cannot use here."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_cli(bin_dir, "agy")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    connections = tmp_path / "agents.toml"
    connections.write_text(
        '[connections.antigravity]\nlabel = "Antigravity"\nharness = "antigravity"\n'
        'enabled = true\nexecutable = "agy"\nmodels = ["gemini-3-pro"]\n'
        'default_model = "gemini-3-pro"\n',
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(connections)
    entry = SimpleNamespace(trusted=False)
    restricted = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=fake_engine,
        entry_of=lambda: entry,
    )

    rows = {row["id"]: row for row in restricted.connection_choices(settings.root)}
    assert rows["antigravity"]["refused_here"] == "ANTIGRAVITY_RESTRICTED"

    entry.trusted = True
    rows = {row["id"]: row for row in restricted.connection_choices(settings.root)}
    assert rows["antigravity"]["refused_here"] is None


def test_an_unknown_connection_is_refused_with_its_code(client: TestClient) -> None:
    response = client.post("/api/sessions", json={"connection": "nope"})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "connection_unknown"
    assert detail["params"] == {"connection": "nope"}
    assert "use one of these ids" in detail["message"]


def test_an_effort_the_model_does_not_offer_is_refused_with_its_code(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/sessions",
        json={"connection": "effortful", "model": "m-effort", "effort": "xhigh"},
    )

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "effort_not_offered"
    assert detail["params"] == {"model": "m-effort", "effort": "xhigh"}


def test_a_session_starts_with_the_effort_the_model_offers(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    response = client.post(
        "/api/sessions",
        json={"connection": "effortful", "model": "m-effort", "effort": "high"},
    )

    assert response.status_code == 200, response.text
    assert fake_engine.start_calls[-1].effort == "high"


def _with_accept_edits(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch, connection_id: str
) -> None:
    """Make one connection's agent advertise ``acceptEdits``, as Claude Code does."""
    original = catalog.info

    def info(connection):  # noqa: ANN001, ANN202
        row = original(connection)
        if connection.id == connection_id:
            row.capabilities.permission_modes = ["default", "acceptEdits", "auto"]
        return row

    monkeypatch.setattr(catalog, "info", info)


def test_a_worker_in_a_restricted_project_stays_in_default(
    client: TestClient,
    catalog: ConnectionCatalog,
    monkeypatch: pytest.MonkeyPatch,
    fake_engine: FakeEngine,
) -> None:
    """Only a Trusted project starts a worker in auto."""
    _with_accept_edits(catalog, monkeypatch, "deepseek")

    response = client.post(
        "/api/sessions",
        json={"kind": "worker", "connection": "deepseek", "model": "deepseek-v4-flash"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["permission_mode"] == "default"
    assert fake_engine.start_calls[-1].permission_mode == "default"


def test_a_worker_stays_in_default_when_the_agent_lacks_accept_edits(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/sessions",
        json={"kind": "worker", "connection": "deepseek", "model": "deepseek-v4-flash"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["permission_mode"] == "default"


def test_an_orchestrator_without_a_mode_stays_in_default(
    client: TestClient, catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_accept_edits(catalog, monkeypatch, "deepseek")

    response = client.post(
        "/api/sessions",
        json={"kind": "reasoning", "connection": "deepseek", "model": "deepseek-v4-flash"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["permission_mode"] == "default"


def test_an_explicit_default_for_a_worker_is_kept(
    client: TestClient, catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_accept_edits(catalog, monkeypatch, "deepseek")

    response = client.post(
        "/api/sessions",
        json={
            "kind": "worker",
            "connection": "deepseek",
            "model": "deepseek-v4-flash",
            "permission_mode": "default",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["permission_mode"] == "default"


def test_an_engine_that_refuses_a_saved_model_leaves_no_session(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    """A stale saved list can name a model the agent no longer has: one readable error."""
    fake_engine.start_error = RuntimeError("model not found: deepseek-v4-flash")

    response = client.post("/api/sessions", json={"connection": "deepseek"})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["code"] == "engine_start_failed"
    assert detail["params"] == {"connection": "DeepSeek"}
    assert "model not found" in detail["message"]
    assert client.get("/api/runs").json() == []


# -- create and turn lifecycle --------------------------------------------


def test_create_session_returns_run_summary(
    client: TestClient, settings: Settings, fake_engine: FakeEngine
) -> None:
    summary = create_session(client, title="first chat")

    run_id = summary["run_id"]
    assert run_id.startswith("S-")
    assert summary["kind"] == "session"
    assert summary["connection"] == "deepseek"
    assert summary["model"] == "deepseek-v4-flash"
    assert summary["status"] == "idle"
    assert summary["effective_status"] == "idle"
    assert summary["title"] == "first chat"
    meta = json.loads((settings.runs_dir / f"{run_id}.meta.json").read_text(encoding="utf-8"))
    assert meta["kind"] == "session"
    assert meta["cwd"] == str(settings.root)
    assert fake_engine.start_calls[0].cwd == settings.root
    assert fake_engine.start_calls[0].endpoint == "https://api.deepseek.com/anthropic"
    assert fake_engine.start_calls[0].harness == "claude-code"
    assert "ANTHROPIC_AUTH_TOKEN" not in fake_engine.start_calls[0].env


def test_send_writes_the_user_message_and_the_engine_lines(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client)["run_id"]

    response = send(client, session_id, "hello")

    assert response.status_code == 202
    wait_status(client, session_id, "idle")
    lines = jsonl(settings, session_id)
    assert [line["type"] for line in lines] == [
        "init",
        "update",
        "system",
        "assistant",
        "result",
    ]
    assert lines[0]["source"] == "acp"
    assert lines[0]["init"] == {"model": "deepseek-v4-flash"}
    assert lines[1]["update"] == {
        "sessionUpdate": "user_message_chunk",
        "content": {"type": "text", "text": "hello"},
    }
    assert lines[2]["subtype"] == "init"
    assert lines[3]["message"]["content"][0]["text"] == "echo: hello"
    assert lines[4]["subtype"] == "success"

    parsed = events(client, session_id)
    texts = [chunk_text(event) for event in parsed if chunk_text(event) is not None]
    assert texts == ["hello", "echo: hello"]
    assert [event["type"] for event in parsed if event["type"] == "turn_end"] == ["turn_end"]
    meta = json.loads((settings.runs_dir / f"{session_id}.meta.json").read_text(encoding="utf-8"))
    assert meta["engine_session_id"] == "sdk-fake-session"


def test_every_turn_records_its_model_ahead_of_the_user_message(
    client: TestClient, settings: Settings
) -> None:
    """The thread reads a turn's model from the latest ``init`` event."""
    session_id = create_session(client)["run_id"]

    for text in ("one", "two"):
        send(client, session_id, text)
        wait_status(client, session_id, "idle")

    parsed = events(client, session_id)
    ours = [
        (event["seq"], event["init"]["model"])
        for event in parsed
        if event["type"] == "init" and event["source"] == "acp"
    ]
    assert [model for _, model in ours] == ["deepseek-v4-flash", "deepseek-v4-flash"]
    firsts = [event["seq"] for event in parsed if chunk_text(event) in ("one", "two")]
    assert all(init_seq < first for (init_seq, _), first in zip(ours, firsts, strict=True))


def test_partial_deltas_are_not_written(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]

    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")

    raw = (settings.runs_dir / f"{session_id}.jsonl").read_text(encoding="utf-8")
    assert "echo: " not in raw.replace("echo: hello", "")  # only the complete message
    assert "stream_event" not in raw


def test_send_during_turn_conflicts(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]
    assert send(client, session_id, "interrupt me").status_code == 202
    wait_status(client, session_id, "running")

    response = send(client, session_id, "hello")

    assert response.status_code == 409
    client.post(f"/api/sessions/{session_id}/interrupt")
    wait_status(client, session_id, "idle")
    assert fake_engine.sessions[0].interrupted is True


def test_interrupt_stops_the_turn(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]
    send(client, session_id, "interrupt me")
    wait_event(client, session_id, lambda event: chunk_text(event) == "working")

    response = client.post(f"/api/sessions/{session_id}/interrupt")

    assert response.status_code == 202
    wait_status(client, session_id, "idle")
    result = wait_event(client, session_id, lambda event: event["type"] == "turn_end")
    assert result["turn"]["is_error"] is True
    assert result["turn"]["text"] == "interrupted"


class TestApprovals:
    def test_allow(self, client: TestClient, settings: Settings, fake_engine: FakeEngine) -> None:
        session_id = create_session(client)["run_id"]

        send(client, session_id, "tool")
        approval = wait_approval(client, session_id)
        assert approval["tool_name"] == "Bash"
        assert approval["input"] == {"command": "ls -la"}
        assert approval["tool_use_id"] == "toolu_fake"
        assert wait_status(client, session_id, "waiting_approval")

        response = decide(client, session_id, approval["approval_id"], "allow")

        assert response.status_code == 200
        wait_status(client, session_id, "idle")
        parsed = events(client, session_id)
        types = [event["type"] for event in parsed]
        assert "permission_request" in types
        assert "permission_resolved" in types
        resolved = next(event for event in parsed if event["type"] == "permission_resolved")
        assert resolved["permission"]["outcome"] == {"outcome": "selected", "optionId": "allow"}
        assert resolved["permission"]["approval_id"] == approval["approval_id"]
        tool_result = wait_event(
            client, session_id, lambda event: tool_update_text(event) is not None
        )
        assert tool_update_text(tool_result) == "total 0"
        assert fake_engine.sessions[0].sent == ["tool"]

    def test_deny_carries_the_user_message(self, client: TestClient, settings: Settings) -> None:
        session_id = create_session(client)["run_id"]
        send(client, session_id, "tool")
        approval = wait_approval(client, session_id)

        decide(client, session_id, approval["approval_id"], "deny", "not now")

        wait_status(client, session_id, "idle")
        tool_result = wait_event(
            client, session_id, lambda event: tool_update_text(event) == "not now"
        )
        assert tool_result["update"]["status"] == "failed"
        resolved = wait_event(
            client, session_id, lambda event: event["type"] == "permission_resolved"
        )
        assert resolved["permission"]["outcome"] == {"outcome": "selected", "optionId": "deny"}

    def test_allow_always_does_not_cover_a_longer_command(
        self, client: TestClient, settings: Settings
    ) -> None:
        session_id = create_session(client)["run_id"]
        send(client, session_id, "tool")
        approval = wait_approval(client, session_id)
        decide(client, session_id, approval["approval_id"], "allow_always")
        wait_status(client, session_id, "idle")

        send(client, session_id, "tool2")  # "ls -la /tmp" is not "ls -la": the card comes back
        second = wait_approval(client, session_id)
        assert second["input"] == {"command": "ls -la /tmp"}
        decide(client, session_id, second["approval_id"], "allow")
        wait_status(client, session_id, "idle")

        request_events = [
            event for event in events(client, session_id) if event["type"] == "permission_request"
        ]
        assert len(request_events) == 2

    def test_allow_always_does_not_cover_other_commands(self, client: TestClient) -> None:
        session_id = create_session(client)["run_id"]
        send(client, session_id, "tool")
        approval = wait_approval(client, session_id)
        decide(client, session_id, approval["approval_id"], "allow_always")
        wait_status(client, session_id, "idle")

        send(client, session_id, "tool-git")

        second = wait_approval(client, session_id)
        assert second["input"] == {"command": "git status"}
        decide(client, session_id, second["approval_id"], "allow")
        wait_status(client, session_id, "idle")

    def test_allow_always_covers_only_the_exact_command(self, client: TestClient) -> None:
        session_id = create_session(client)["run_id"]
        send(client, session_id, "tool-git")
        approval = wait_approval(client, session_id)
        decide(client, session_id, approval["approval_id"], "allow_always")
        wait_status(client, session_id, "idle")

        send(client, session_id, "tool-git2")  # "git status -s" is not "git status"
        longer = wait_approval(client, session_id)
        assert longer["input"] == {"command": "git status -s"}
        decide(client, session_id, longer["approval_id"], "allow")
        wait_status(client, session_id, "idle")

        send(client, session_id, "tool-git-push")  # another command, another card
        pushed = wait_approval(client, session_id)
        assert pushed["input"] == {"command": "git push"}
        decide(client, session_id, pushed["approval_id"], "allow")
        wait_status(client, session_id, "idle")

    def test_unknown_approval_is_404(self, client: TestClient) -> None:
        session_id = create_session(client)["run_id"]

        response = decide(client, session_id, "ap-nope", "allow")

        assert response.status_code == 404


# -- status, errors, secrets ----------------------------------------------


def test_status_transitions_and_close(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]
    assert wait_status(client, session_id, "idle")["status"] == "idle"

    send(client, session_id, "tool")
    wait_status(client, session_id, "waiting_approval")
    approval = wait_approval(client, session_id)
    decide(client, session_id, approval["approval_id"], "allow")
    wait_status(client, session_id, "idle")

    response = client.post(f"/api/sessions/{session_id}/close")

    assert response.status_code == 200
    assert wait_status(client, session_id, "done")["status"] == "done"
    assert fake_engine.sessions[0].closed is True
    assert send(client, session_id, "hello").status_code == 409


def test_engine_failure_marks_the_run_error(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]
    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")

    # A later turn: a first turn that crashes now leaves no session at all.
    send(client, session_id, "fail")

    run = wait_status(client, session_id, "error")
    assert run["error"]
    assert "engine exploded" in run["error"]
    assert KEY not in run["error"]
    meta = json.loads((settings.runs_dir / f"{session_id}.meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "error"
    assert meta["error"]


def test_permission_mode_change(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]

    response = client.post(
        f"/api/sessions/{session_id}/permission-mode",
        json={"mode": "acceptEdits"},
    )

    assert response.status_code == 200
    assert fake_engine.sessions[0].permission_modes == ["acceptEdits"]
    invalid = client.post(f"/api/sessions/{session_id}/permission-mode", json={"mode": "yolo"})
    assert invalid.status_code == 422
    plan = client.post(f"/api/sessions/{session_id}/permission-mode", json={"mode": "plan"})
    assert plan.status_code == 422


def test_a_new_session_refuses_plan_as_a_permission_mode(client: TestClient) -> None:
    response = client.post(
        "/api/sessions",
        json={"connection": "deepseek", "permission_mode": "plan"},
    )

    assert response.status_code == 422


def test_unknown_session_is_404(client: TestClient) -> None:
    assert client.get("/api/sessions/S-nope/approvals").status_code == 404
    assert send(client, "S-nope", "hi").status_code == 404
    assert client.post("/api/sessions/S-nope/close").status_code == 404


# -- runs integration (AC3) -----------------------------------------------


def test_session_appears_in_runs_and_events_pair_tool_use(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client)["run_id"]
    send(client, session_id, "tool")
    approval = wait_approval(client, session_id)
    decide(client, session_id, approval["approval_id"], "allow")
    wait_status(client, session_id, "idle")

    runs = client.get("/api/runs").json()
    assert session_id in {run["run_id"] for run in runs}

    parsed = RunRegistry(settings.runs_dir).events(session_id)
    tool_uses = {
        event.update["toolCallId"]: event
        for event in parsed
        if event.update and event.update["sessionUpdate"] == "tool_call"
    }
    tool_results = {
        event.update["toolCallId"]: event
        for event in parsed
        if event.update and event.update["sessionUpdate"] == "tool_call_update"
    }
    assert set(tool_uses) == {"toolu_fake"}
    assert set(tool_results) == {"toolu_fake"}
    assert tool_uses["toolu_fake"].update["name"] == "Bash"
    assert tool_results["toolu_fake"].update["content"][0]["content"]["text"] == "total 0"


# -- websocket -------------------------------------------------------------


def test_websocket_snapshot_delta_and_approval(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]

    with client.websocket_connect(f"{WS_BASE_URL}/ws/sessions/{session_id}") as websocket:
        snapshot = websocket.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["summary"]["run_id"] == session_id
        assert snapshot["events"] == []
        assert snapshot["approvals"] == []

        send(client, session_id, "tool")
        delta = None
        approval = None
        for _ in range(8):
            message = websocket.receive_json()
            if message["type"] == "delta":
                delta = message["text"]
            elif message["type"] == "approval":
                approval = message
            if delta is not None and approval is not None:
                break
        assert delta == "using "
        assert approval is not None
        assert approval["tool_name"] == "Bash"
        assert approval["input"] == {"command": "ls -la"}

        decide(client, session_id, approval["approval_id"], "allow")
        resolved = False
        for _ in range(10):
            message = websocket.receive_json()
            if message["type"] == "events" and any(
                event["type"] == "permission_resolved" for event in message["events"]
            ):
                resolved = True
                break
        assert resolved


def test_websocket_redacts_secrets(client: TestClient) -> None:
    session_id = create_session(client)["run_id"]

    with client.websocket_connect(f"{WS_BASE_URL}/ws/sessions/{session_id}") as websocket:
        websocket.receive_json()  # snapshot
        send(client, session_id, "echo key")
        received = []
        for _ in range(20):
            received.append(websocket.receive_json())
            if received[-1]["type"] == "summary" and (
                received[-1]["summary"]["effective_status"] == "idle"
            ):
                break

    assert KEY not in json.dumps(received)


def test_websocket_unknown_session_is_closed(client: TestClient) -> None:
    from starlette.websockets import WebSocketDisconnect

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"{WS_BASE_URL}/ws/sessions/S-nope") as ws,
    ):
        ws.receive_json()


def test_first_message_names_an_untitled_session(client: TestClient) -> None:
    session_id = create_session(client)["run_id"]
    send(client, session_id, "\n  Fix the   recap tab\nsecond line")
    wait_status(client, session_id, "idle")

    run = client.get(f"/api/runs/{session_id}").json()
    assert run["title"] == "Fix the recap tab"
    assert run["task"] == "Fix the recap tab"

    send(client, session_id, "another message")
    wait_status(client, session_id, "idle")
    run = client.get(f"/api/runs/{session_id}").json()
    assert run["title"] == "Fix the recap tab"


def test_explicit_title_is_kept_by_the_first_message(client: TestClient) -> None:
    session_id = create_session(client, title="mine")["run_id"]
    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")
    assert client.get(f"/api/runs/{session_id}").json()["title"] == "mine"
