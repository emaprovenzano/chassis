"""A server stop closes the engines in an orderly way and leaves the sessions restorable."""

from __future__ import annotations

import asyncio
import json
import time

from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session, send, wait_status, wait_until
from test_lifecycle import restart

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.sessions.manager import SessionManager


def meta(settings: Settings, session_id: str) -> dict:
    return json.loads((settings.runs_dir / f"{session_id}.meta.json").read_text(encoding="utf-8"))


def stop_server(client: TestClient, manager: SessionManager, timeout: float = 4.0) -> None:
    client.portal.call(manager.shutdown, timeout)  # type: ignore[union-attr]


def test_a_stop_closes_the_engines_and_keeps_the_sessions_restorable(
    client: TestClient, manager: SessionManager, fake_engine: FakeEngine, settings: Settings
) -> None:
    calm = create_session(client)["run_id"]
    busy = create_session(client)["run_id"]
    assert send(client, busy, "interrupt me").status_code == 202
    wait_status(client, busy, "running")

    stop_server(client, manager)

    assert all(session.closed for session in fake_engine.sessions)
    for session_id in (calm, busy):
        saved = meta(settings, session_id)
        assert (saved["status"], saved["live"], saved["ended_at"]) == ("idle", False, None)
    assert meta(settings, busy)["interrupted"] is True  # a turn was running
    assert "interrupted" not in meta(settings, calm)
    # the log is intact and the session can be resumed from it
    assert (settings.runs_dir / f"{busy}.jsonl").exists()
    run = client.get(f"/api/runs/{busy}").json()
    assert (run["live"], run["interrupted"]) == (False, True)


def test_a_session_that_does_not_close_in_time_does_not_hold_the_stop(
    client: TestClient, manager: SessionManager, fake_engine: FakeEngine
) -> None:
    create_session(client)

    async def never_closes() -> None:
        await asyncio.sleep(30)

    fake_engine.sessions[0].close = never_closes  # type: ignore[method-assign]
    started = time.monotonic()
    stop_server(client, manager, timeout=0.3)

    assert time.monotonic() - started < 3


def test_an_approval_denied_by_a_stop_is_resolved_in_the_log_and_gone_after_a_restore(
    client: TestClient,
    manager: SessionManager,
    fake_engine: FakeEngine,
    settings: Settings,
    catalog: ConnectionCatalog,
) -> None:
    """No phantom card after a stop: the session reads as interrupted."""
    session_id = create_session(client)["run_id"]
    assert send(client, session_id, "tool").status_code == 202
    approval = wait_until(
        lambda: client.get(f"/api/sessions/{session_id}/approvals").json() or None,
        message="no approval",
    )[0]

    stop_server(client, manager)

    lines = [
        json.loads(line)
        for line in (settings.runs_dir / f"{session_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    resolved = [line["permission"] for line in lines if line.get("type") == "permission_resolved"]
    assert [(item["approval_id"], item["outcome"]) for item in resolved] == [
        (approval["approval_id"], {"outcome": "selected", "optionId": "deny"})
    ]
    assert fake_engine.sessions[0].interrupted  # the turn is stopped, not left to finish

    _, restarted = restart(settings, catalog, FakeEngine())
    with restarted as second:
        assert second.get(f"/api/sessions/{session_id}/approvals").json() == []
        run = second.get(f"/api/runs/{session_id}").json()
        assert (run["live"], run["interrupted"]) == (False, True)
