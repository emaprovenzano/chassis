"""Session lifecycle: restart restore, rename, fork, stop and mark-done."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from fake_engine import SDK_SESSION_ID, FakeEngine
from fastapi.testclient import TestClient
from session_helpers import (
    AUTH,
    BASE_URL,
    create_session,
    events,
    send,
    wait_status,
    wait_until,
)

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.engines.base import SessionCapabilities
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager
from chassis.usage.service import UsageService


def meta(settings: Settings, session_id: str) -> dict:
    path = settings.runs_dir / f"{session_id}.meta.json"
    return json.loads(path.read_text(encoding="utf-8"))


def restart(
    settings: Settings, catalog: ConnectionCatalog, engine: FakeEngine
) -> tuple[SessionManager, TestClient]:
    """Build a fresh manager + client over the same runs directory."""
    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=engine,
    )
    app = create_app(settings, catalog=catalog, session_manager=manager)
    return manager, TestClient(app, headers=AUTH, base_url=BASE_URL)


def write_restorable(settings: Settings, session_id: str, **overrides: object) -> None:
    data: dict[str, object] = {
        "run_id": session_id,
        "task": "chat",
        "kind": "session",
        "connection": "deepseek",
        "model": "deepseek-v4-flash",
        "cwd": str(settings.root),
        "status": "running",
        "started_at": "2026-10-20T10:00:00+00:00",
        "title": "chat",
        "permission_mode": "default",
        "engine_session_id": None,
        "error": None,
    }
    data.update(overrides)
    (settings.runs_dir / f"{session_id}.meta.json").write_text(
        json.dumps(data), encoding="utf-8", newline="\n"
    )
    (settings.runs_dir / f"{session_id}.jsonl").write_text("", encoding="utf-8", newline="\n")


# -- restore ---------------------------------------------------------------


def test_restored_session_resumes_after_restart(
    client: TestClient, settings: Settings, catalog: ConnectionCatalog
) -> None:
    session_id = create_session(client, title="persisted")["run_id"]
    assert send(client, session_id, "hello").status_code == 202
    wait_status(client, session_id, "idle")
    original = meta(settings, session_id)
    assert original["engine_session_id"] == SDK_SESSION_ID

    engine = FakeEngine()
    manager, restart_client = restart(settings, catalog, engine)
    with restart_client as second:
        run = second.get(f"/api/runs/{session_id}").json()
        assert run["effective_status"] == "idle"
        assert run["live"] is False
        assert run["title"] == "persisted"

        assert send(second, session_id, "again").status_code == 202
        wait_until(
            lambda: bool(engine.sessions) and engine.sessions[0].sent == ["again"],
            message="restored session did not resume",
        )
        wait_until(
            lambda: (
                sum(1 for event in events(second, session_id) if event["type"] == "turn_end") == 2
            ),
            message="second turn did not finish",
        )
        resumed = second.get(f"/api/runs/{session_id}").json()
        assert resumed["live"] is True

    assert engine.start_calls[0].resume_session_id == SDK_SESSION_ID
    assert engine.start_calls[0].fork_session is False
    assert manager.get(session_id).engine_session_id == SDK_SESSION_ID
    lines = [
        json.loads(line)
        for line in (settings.runs_dir / f"{session_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    user_lines = [
        line
        for line in lines
        if (line.get("update") or {}).get("sessionUpdate") == "user_message_chunk"
    ]
    assert len(user_lines) == 2
    assert meta(settings, session_id)["started_at"] == original["started_at"]


def test_a_session_restored_mid_turn_says_it_was_interrupted(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    """A status still running on disk means the server stopped during a turn."""
    midturn, calm = "S-20261020-130000-aaaa", "S-20261020-130001-bbbb"
    write_restorable(settings, midturn, status="running", engine_session_id="sdk-1")
    write_restorable(settings, calm, status="idle", engine_session_id="sdk-2")

    _, restart_client = restart(settings, catalog, FakeEngine())
    with restart_client as second:
        hurt = second.get(f"/api/runs/{midturn}").json()
        fine = second.get(f"/api/runs/{calm}").json()

    assert (hurt["live"], hurt["interrupted"]) == (False, True)
    assert (fine["live"], fine["interrupted"]) == (False, None)

    # a second restart without resuming keeps the fact; resuming ends it
    engine = FakeEngine()
    _, again = restart(settings, catalog, engine)
    with again as third:
        assert third.get(f"/api/runs/{midturn}").json()["interrupted"] is True
        reopened = third.post(f"/api/sessions/{midturn}/reopen")
        assert reopened.status_code == 200
        assert third.get(f"/api/runs/{midturn}").json()["interrupted"] is None


def test_a_stored_plan_is_restored_as_default(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    session_id = "S-restore-plan"
    write_restorable(
        settings,
        session_id,
        permission_mode="plan",
        status="idle",
        engine_session_id="sdk-1",
    )
    manager, restart_client = restart(settings, catalog, FakeEngine())

    session = manager.get(session_id)

    assert session.permission_mode == "default"
    assert asyncio.run(session.summary()).permission_mode == "default"
    assert meta(settings, session_id)["permission_mode"] == "default"
    with restart_client as second:
        assert second.get(f"/api/runs/{session_id}").json()["permission_mode"] == "default"


def test_restore_without_engine_session_id_becomes_error(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    session_id = "S-20261020-120000-abcd"
    write_restorable(settings, session_id)

    _, restart_client = restart(settings, catalog, FakeEngine())
    with restart_client as second:
        run = second.get(f"/api/runs/{session_id}").json()
        assert run["effective_status"] == "error"
        assert run["error"] == "cannot resume: no engine session id"
        assert run["live"] is False
        assert send(second, session_id, "hello").status_code == 409

    persisted = meta(settings, session_id)
    assert persisted["status"] == "error"
    assert persisted["live"] is False


def test_rename_restored_session(
    client: TestClient, settings: Settings, catalog: ConnectionCatalog
) -> None:
    session_id = create_session(client, title="old")["run_id"]
    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")
    _, restart_client = restart(settings, catalog, FakeEngine())

    with restart_client as second:
        response = second.patch(f"/api/sessions/{session_id}", json={"title": "renamed"})
        assert response.status_code == 200
        assert response.json()["title"] == "renamed"
        assert response.json()["effective_status"] == "idle"
        assert response.json()["live"] is False

    assert meta(settings, session_id)["title"] == "renamed"


# -- rename and fork -------------------------------------------------------


def test_rename_updates_title_and_task(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client, title="old")["run_id"]

    response = client.patch(f"/api/sessions/{session_id}", json={"title": "new name"})

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "new name"
    assert body["task"] == "new name"
    assert body["live"] is True
    persisted = meta(settings, session_id)
    assert persisted["title"] == "new name"
    assert persisted["task"] == "new name"
    invalid = client.patch(f"/api/sessions/{session_id}", json={"title": ""})
    assert invalid.status_code == 422


def test_a_user_rename_is_remembered_across_a_restart(
    client: TestClient, settings: Settings, catalog: ConnectionCatalog
) -> None:
    session_id = create_session(client, title="old")["run_id"]

    response = client.patch(f"/api/sessions/{session_id}", json={"title": "renamed"})

    assert response.status_code == 200
    assert response.json()["title_by_user"] is True
    assert meta(settings, session_id)["title_by_user"] is True

    manager, restart_client = restart(settings, catalog, FakeEngine())
    with restart_client as second:
        run = second.get(f"/api/runs/{session_id}").json()
        assert run["title"] == "renamed"
        assert run["title_by_user"] is True
        assert manager.get(session_id).title_by_user is True


def test_the_first_line_title_is_not_the_users(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]

    assert send(client, session_id, "  first line  \nsecond line").status_code == 202
    wait_status(client, session_id, "idle")

    run = client.get(f"/api/runs/{session_id}").json()
    assert run["title"] == "first line"
    assert run["title_by_user"] is None
    assert "title_by_user" not in meta(settings, session_id)


def test_fork_creates_child_with_sdk_resume(client: TestClient, fake_engine: FakeEngine) -> None:
    parent_id = create_session(client, title="Chat", permission_mode="acceptEdits")["run_id"]
    send(client, parent_id, "hello")
    wait_status(client, parent_id, "idle")

    response = client.post(f"/api/sessions/{parent_id}/fork")

    assert response.status_code == 200, response.text
    child = response.json()
    assert child["run_id"] != parent_id
    assert child["kind"] == "session"
    assert child["parent"] == parent_id
    assert child["title"] == "Chat (fork)"
    assert child["connection"] == "deepseek"
    assert child["model"] == "deepseek-v4-flash"
    assert child["permission_mode"] == "acceptEdits"
    config = fake_engine.start_calls[-1]
    assert config.resume_session_id == SDK_SESSION_ID
    assert config.fork_session is True
    assert send(client, child["run_id"], "child").status_code == 202
    wait_until(lambda: fake_engine.sessions[-1].sent == ["child"])


def test_fork_without_engine_session_id_is_rejected(client: TestClient) -> None:
    session_id = create_session(client)["run_id"]

    response = client.post(f"/api/sessions/{session_id}/fork")

    assert response.status_code == 400
    assert "engine session id" in response.json()["detail"]


def test_fork_of_a_live_session_whose_agent_cannot_fork_is_refused(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    parent_id = create_session(client)["run_id"]
    send(client, parent_id, "hello")
    wait_status(client, parent_id, "idle")
    fake_engine.sessions[0].capabilities = SessionCapabilities(fork=False)
    started = len(fake_engine.start_calls)

    response = client.post(f"/api/sessions/{parent_id}/fork")

    assert response.status_code == 400
    assert "forking" in response.json()["detail"]
    assert len(fake_engine.start_calls) == started


# -- run actions for sessions ---------------------------------------------


def test_stop_session_closes_it(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]

    response = client.post(f"/api/runs/{session_id}/stop")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert body["effective_status"] == "done"
    assert body["live"] is False
    assert fake_engine.sessions[0].closed is True
    assert client.post(f"/api/runs/{session_id}/stop").status_code == 409


def test_mark_done_closes_live_session(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]
    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")

    response = client.post(f"/api/runs/{session_id}/mark-done")

    assert response.status_code == 200
    assert response.json()["effective_status"] == "done"
    assert response.json()["live"] is False
    assert fake_engine.sessions[0].closed is True
    again = client.post(f"/api/runs/{session_id}/mark-done")
    assert again.status_code == 409


def test_restored_session_can_be_closed_or_marked_done(
    client: TestClient, settings: Settings, catalog: ConnectionCatalog
) -> None:
    closed_id = create_session(client, title="closed")["run_id"]
    done_id = create_session(client, title="done")["run_id"]
    for session_id in (closed_id, done_id):
        send(client, session_id, "hello")
        wait_status(client, session_id, "idle")
    engine = FakeEngine()
    _, restart_client = restart(settings, catalog, engine)

    with restart_client as second:
        closed = second.post(f"/api/sessions/{closed_id}/close")
        assert closed.status_code == 200
        assert second.get(f"/api/runs/{closed_id}").json()["effective_status"] == "done"

        done = second.post(f"/api/runs/{done_id}/mark-done")
        assert done.status_code == 200
        assert done.json()["effective_status"] == "done"
        assert done.json()["live"] is False

    # no session is resumed (the headless extraction of the closed chat may start its own)
    assert [c for c in engine.start_calls if c.cwd.name != "extraction"] == []
    for session_id in (closed_id, done_id):
        persisted = meta(settings, session_id)
        assert persisted["status"] == "done"
        assert persisted["ended_at"]
        assert (settings.runs_dir / f"{session_id}.jsonl").exists()


# -- SDK rate limits ------------------------------------------------------


def test_rate_limit_events_are_kept_in_memory(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    service = UsageService(
        catalog,
        statusline_file=settings.statusline_file,
        balance_probe=lambda connection_id: None,
    )
    engine = FakeEngine()
    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=engine,
        usage=service,
    )
    app = create_app(settings, catalog=catalog, session_manager=manager, usage_service=service)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as client:
        session_id = create_session(client, connection="claude-pro")["run_id"]
        send(client, session_id, "rate limit")
        wait_status(client, session_id, "idle")

    claude = {row["connection"]: row for row in service.usage()["connections"]}["claude-pro"]
    assert claude["windows"] == [
        {
            "name": "5h",
            "used_percentage": 42.5,
            "resets_at": datetime.fromtimestamp(1792495800, UTC).isoformat(),
        }
    ]
    raw = (settings.runs_dir / f"{session_id}.jsonl").read_text(encoding="utf-8")
    assert "rate_limit" not in raw


# -- received-at stamps ---------------------------------------------------


def test_every_stream_line_carries_a_time(settings: Settings, catalog: ConnectionCatalog) -> None:
    """Thinking and tool lines have no time of their own: the log stamps when it got them."""
    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=FakeEngine(),
    )
    app = create_app(settings, catalog=catalog, session_manager=manager)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as client:
        session_id = create_session(client, connection="claude-pro")["run_id"]
        send(client, session_id, "hello")
        wait_status(client, session_id, "idle")

    lines = [
        json.loads(line)
        for line in (settings.runs_dir / f"{session_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert lines
    assert all(line.get("timestamp") or line.get("ts") for line in lines)


def test_auto_title_keeps_a_long_first_line_whole() -> None:
    from chassis.sessions.constants import auto_title

    line = "Fix the sidebar row so that a very long first message is not cut " * 2

    assert auto_title(f"\n  {line}\nsecond line") == " ".join(line.split())
    assert auto_title("x" * 500).endswith("…")
