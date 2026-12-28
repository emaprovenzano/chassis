"""The reasoning effort of an open session changes like ``/effort`` does."""

from __future__ import annotations

from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session, send, wait_status

from chassis.sessions.manager import SessionManager


def set_effort(client: TestClient, session_id: str, effort: str):
    return client.post(f"/api/sessions/{session_id}/effort", json={"effort": effort})


def effort_of(client: TestClient, session_id: str) -> str | None:
    runs = client.get("/api/runs").json()
    run = next(item for item in runs if item["run_id"] == session_id)
    return (run.get("config_options") or {}).get("effort")


def test_claude_code_takes_the_effort_command_as_a_message(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    session_id = create_session(client)["run_id"]

    assert set_effort(client, session_id, "high").status_code == 200
    wait_status(client, session_id, "idle")
    assert set_effort(client, session_id, "default").status_code == 200

    assert fake_engine.sessions[0].sent == ["/effort high", "/effort auto"]
    assert effort_of(client, session_id) == "default"


def test_claude_code_refuses_an_unknown_level(client: TestClient, fake_engine: FakeEngine) -> None:
    session_id = create_session(client)["run_id"]

    assert set_effort(client, session_id, "turbo").status_code == 400
    assert fake_engine.sessions[0].sent == []


def test_an_engine_that_can_set_it_is_asked_directly(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    session_id = create_session(client)["run_id"]
    asked: list[str] = []

    async def set_option(value: str) -> None:
        asked.append(value)

    fake_engine.sessions[0].set_effort = set_option  # type: ignore[attr-defined]

    assert set_effort(client, session_id, "low").status_code == 200
    assert asked == ["low"]
    assert fake_engine.sessions[0].sent == []  # no message: nothing in the thread, no tokens
    assert effort_of(client, session_id) == "low"


def test_an_engine_that_refuses_gives_one_readable_error(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    session_id = create_session(client)["run_id"]

    async def refuse(value: str) -> None:
        raise RuntimeError("agent advertises no effort option for this model")

    fake_engine.sessions[0].set_effort = refuse  # type: ignore[attr-defined]
    response = set_effort(client, session_id, "low")

    assert response.status_code == 400
    assert "no effort option" in response.json()["detail"]
    assert effort_of(client, session_id) is None


def test_the_effort_waits_for_the_running_turn(client: TestClient) -> None:
    session_id = create_session(client)["run_id"]
    assert send(client, session_id, "interrupt me").status_code == 202

    refused = set_effort(client, session_id, "high")
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "turn_in_progress"


def test_the_effort_of_a_stopped_session_does_not_start_the_agent(
    client: TestClient, manager: SessionManager, fake_engine: FakeEngine
) -> None:
    """A session whose engine is stopped (idle for 5 min, or restored after a
    restart) took the whole agent start (about a second, more with a long history) to change the
    effort; the agent set-effort call itself takes 10-20 ms. Now the value is kept and the next
    message starts the agent with it."""
    session_id = create_session(client)["run_id"]
    send(client, session_id, "hello")
    wait_status(client, session_id, "idle")
    session = manager.get(session_id)
    client.portal.call(session.suspend)
    assert not session.is_live()
    started = len(fake_engine.start_calls)

    assert set_effort(client, session_id, "low").status_code == 200

    assert len(fake_engine.start_calls) == started  # no agent started for it
    assert effort_of(client, session_id) == "low"
    assert send(client, session_id, "again").status_code == 202
    wait_status(client, session_id, "idle")
    assert fake_engine.start_calls[-1].effort == "low"
