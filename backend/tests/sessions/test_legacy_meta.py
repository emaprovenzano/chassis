"""Runs written before connections were named (``provider``, ``sdk_session_id``) still work."""

from __future__ import annotations

import json

from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session, events, send, wait_status, wait_until
from test_lifecycle import restart

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings

OLD_ENGINE_ID = "sdk-written-before-the-rename"


def write_old_run(settings: Settings, run_id: str) -> None:
    old = {
        "run_id": run_id,
        "task": "chat",
        "kind": "session",
        "provider": "deepseek",
        "model": "deepseek-v4-flash",
        "cwd": str(settings.root),
        "status": "idle",
        "started_at": "2026-10-20T10:00:00+00:00",
        "title": "old chat",
        "permission_mode": "default",
        "sdk_session_id": OLD_ENGINE_ID,
        "live": False,
    }
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    (settings.runs_dir / f"{run_id}.meta.json").write_text(json.dumps(old), encoding="utf-8")
    (settings.runs_dir / f"{run_id}.jsonl").write_text("", encoding="utf-8")


def test_an_old_meta_lists_opens_and_resumes(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    write_old_run(settings, "S-old")
    engine = FakeEngine()
    _manager, restart_client = restart(settings, catalog, engine)
    with restart_client as client:
        listed = client.get("/api/runs").json()
        row = next(item for item in listed if item["run_id"] == "S-old")
        assert row["connection"] == "deepseek"
        assert row["engine_session_id"] == OLD_ENGINE_ID
        assert row["harness"] == "claude-code"  # derived from the connection when the meta has none
        assert "provider" not in row and "sdk_session_id" not in row

        opened = client.get(f"/api/runs/{row['run_id']}")
        assert opened.status_code == 200
        assert events(client, "S-old") == []

        assert send(client, "S-old", "again").status_code == 202
        wait_until(
            lambda: bool(engine.sessions) and engine.sessions[0].sent == ["again"],
            message="the old session did not resume",
        )
    assert engine.start_calls[0].resume_session_id == OLD_ENGINE_ID
    assert engine.start_calls[0].harness == "claude-code"


def test_a_request_that_still_says_provider_is_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/sessions",
        json={"provider": "deepseek", "model": "deepseek-v4-flash"},
    )
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["connection"] == "deepseek"
    assert summary["harness"] == "claude-code"
    assert summary["resume_command"] is None  # an endpoint: a plain `claude` would not reach it


def test_a_session_on_the_subscription_carries_its_resume_command(client: TestClient) -> None:
    run_id = create_session(client, connection="claude-pro", model="claude-opus-5-5")["run_id"]
    assert send(client, run_id, "hello").status_code == 202
    run = wait_status(client, run_id, "idle")
    assert run["resume_command"] == f"cd {run['cwd']} && claude --resume sdk-fake-session"
