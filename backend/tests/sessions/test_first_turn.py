"""A new session whose first turn fails is not kept."""

from __future__ import annotations

from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session, send, wait_status
from test_lifecycle import restart, write_restorable

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import TRASH_DIR


def runs_of(client: TestClient) -> list[str]:
    return [run["run_id"] for run in client.get("/api/runs").json()]


def test_a_first_turn_the_agent_refuses_creates_no_session(
    client: TestClient, settings: Settings, fake_engine: FakeEngine
) -> None:
    session_id = create_session(client, title="start")["run_id"]

    response = send(client, session_id, "refuse")

    assert response.status_code == 502, response.text
    # A code and the technical text; the person reads a recap, the log the whole text.
    detail = response.json()["detail"]
    assert detail["code"] == "first_turn_failed"
    assert detail["message"] == "Insufficient balance"
    assert detail["params"] == {
        "connection": "DeepSeek",
        "model": "deepseek-v4-flash",
    }
    # Nothing is left in the list, on disk or in the trash, and the agent process is stopped.
    assert session_id not in runs_of(client)
    assert not (settings.runs_dir / f"{session_id}.meta.json").exists()
    assert not (settings.runs_dir.parent / TRASH_DIR / session_id).exists()
    assert fake_engine.sessions[0].closed is True


def test_a_first_turn_that_spoke_before_failing_keeps_the_session(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client, title="start")["run_id"]

    # The agent answered something first: the session exists and the error stays in its thread.
    assert send(client, session_id, "refuse late").status_code == 202
    assert session_id in runs_of(client)
    assert (settings.runs_dir / f"{session_id}.meta.json").exists()


def test_later_turns_are_not_waited_for(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]
    assert send(client, session_id, "hello").status_code == 202
    wait_status(client, session_id, "idle")

    # A failing turn after the first one is an ordinary turn: it never answers 502.
    assert send(client, session_id, "refuse").status_code == 202


def test_a_restored_session_is_never_thrown_away(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    """A session with a log is not new: a failing message keeps its thread."""
    session_id = "S-20261020-120000-abcd"
    write_restorable(settings, session_id, engine_session_id="sdk-old")
    (settings.runs_dir / f"{session_id}.jsonl").write_text(
        '{"source": "acp", "type": "turn_end", "turn": {"stopReason": "end_turn"}}\n',
        encoding="utf-8",
        newline="\n",
    )
    _, restart_client = restart(settings, catalog, FakeEngine())

    with restart_client as second:
        assert send(second, session_id, "refuse").status_code == 202
        assert second.get(f"/api/runs/{session_id}").status_code == 200
