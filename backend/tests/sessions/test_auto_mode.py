"""Workers start in auto in a Trusted project, never in a Restricted one."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fake_engine import FakeEngine

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.errors import InvalidRequest
from chassis.sessions.manager import SessionManager


def _manager(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine, *, trusted: bool
) -> SessionManager:
    return SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=fake_engine,
        meta_dir=settings.meta_dir,
        entry_of=lambda: SimpleNamespace(trusted=trusted),
    )


def test_a_worker_defaults_to_auto_in_a_trusted_project(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    manager = _manager(settings, catalog, fake_engine, trusted=True)
    summary = asyncio.run(
        manager.create(kind="worker", connection="deepseek", model="deepseek-v4-flash")
    )
    assert summary.permission_mode == "auto"
    assert fake_engine.start_calls[-1].permission_mode == "auto"


def test_a_worker_defaults_to_default_in_a_restricted_project(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    manager = _manager(settings, catalog, fake_engine, trusted=False)
    summary = asyncio.run(
        manager.create(kind="worker", connection="deepseek", model="deepseek-v4-flash")
    )
    assert summary.permission_mode == "default"
    assert fake_engine.start_calls[-1].permission_mode == "default"


def test_an_explicit_auto_in_a_restricted_project_is_refused(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    manager = _manager(settings, catalog, fake_engine, trusted=False)
    with pytest.raises(InvalidRequest, match="auto needs a Trusted project"):
        asyncio.run(
            manager.create(
                kind="worker",
                connection="deepseek",
                model="deepseek-v4-flash",
                permission_mode="auto",
            )
        )


def test_switching_to_auto_in_a_restricted_project_is_refused(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    manager = _manager(settings, catalog, fake_engine, trusted=False)
    summary = asyncio.run(
        manager.create(kind="reasoning", connection="deepseek", model="deepseek-v4-flash")
    )
    with pytest.raises(InvalidRequest, match="auto needs a Trusted project"):
        asyncio.run(manager.set_permission_mode(summary.run_id, "auto"))


def test_a_stored_auto_is_restored_as_default_when_the_project_is_restricted(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    from test_lifecycle import write_restorable

    write_restorable(
        settings,
        "S-restore-auto-restricted",
        permission_mode="auto",
        status="idle",
        engine_session_id="sdk-1",
    )
    manager = _manager(settings, catalog, fake_engine, trusted=False)

    session = manager.get("S-restore-auto-restricted")

    assert session.permission_mode == "default"
    assert asyncio.run(session.summary()).permission_mode == "default"


def test_a_stored_auto_stays_auto_when_the_project_is_trusted(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    from test_lifecycle import write_restorable

    write_restorable(
        settings,
        "S-restore-auto-trusted",
        permission_mode="auto",
        status="idle",
        engine_session_id="sdk-1",
    )
    manager = _manager(settings, catalog, fake_engine, trusted=True)

    session = manager.get("S-restore-auto-trusted")

    assert session.permission_mode == "auto"
    assert asyncio.run(session.summary()).permission_mode == "auto"


def test_the_summary_reports_the_live_reviewer_state(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    manager = _manager(settings, catalog, fake_engine, trusted=True)
    created = asyncio.run(
        manager.create(kind="worker", connection="deepseek", model="deepseek-v4-flash")
    )
    session = manager.get(created.run_id)

    assert created.auto_review is False
    fake_engine.sessions[-1].reviewed = True
    assert asyncio.run(session.summary()).auto_review is True
    summary, _, _ = asyncio.run(manager.snapshot(created.run_id))
    assert summary.auto_review is True
    fake_engine.sessions[-1].reviewed = False
    assert asyncio.run(session.summary()).auto_review is False


def test_the_runs_api_reports_the_live_reviewer_state(client, fake_engine) -> None:
    response = client.post(
        "/api/sessions", json={"connection": "deepseek", "model": "deepseek-v4-flash"}
    )
    assert response.status_code == 200, response.text
    session_id = response.json()["run_id"]
    assert response.json()["auto_review"] is False
    fake_engine.sessions[-1].reviewed = True
    assert client.get(f"/api/runs/{session_id}").json()["auto_review"] is True
    listed = next(r for r in client.get("/api/runs").json() if r["run_id"] == session_id)
    assert listed["auto_review"] is True
    fake_engine.sessions[-1].reviewed = False
    assert client.get(f"/api/runs/{session_id}").json()["auto_review"] is False
