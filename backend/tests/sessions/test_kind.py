"""Session kind: the request, old runs, effort and the tier."""

from __future__ import annotations

import json

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL

from chassis.app import create_app
from chassis.runs.schemas import session_kind_of


@pytest.fixture()
def client(settings, catalog, fake_engine: FakeEngine):
    """The full app: a manager with the project's meta dir, so prompts and memory exist."""
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


def post(client: TestClient, body: dict):
    return client.post("/api/sessions", json=body)


@pytest.mark.parametrize(
    ("body", "kind"),
    [({"kind": "reasoning"}, "reasoning"), ({"kind": "worker"}, "worker"), ({}, "worker")],
)
def test_the_kind_comes_from_the_request(
    client: TestClient, fake_engine: FakeEngine, body: dict, kind: str
) -> None:
    response = post(client, body)
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["session_kind"] == kind
    assert summary["role"] is None  # the legacy role is not written any more
    assert summary["tier"] == ("orchestrator" if kind == "reasoning" else "subshell")


def test_the_kind_is_written_to_the_meta(client: TestClient, settings) -> None:
    run_id = post(client, {"kind": "worker"}).json()["run_id"]
    meta = json.loads(
        (settings.state_dir / "runs" / f"{run_id}.meta.json").read_text(encoding="utf-8")
    )
    assert meta["session_kind"] == "worker"
    assert meta["kind"] == "session"  # the run type keeps its meaning


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"kind": "session", "session_kind": "reasoning"}, "reasoning"),
        ({"kind": "session", "session_kind": "worker"}, "worker"),
        ({"kind": "session", "role": "reasoning"}, "reasoning"),
        ({"kind": "session", "role": "docs"}, "worker"),
        ({"kind": "session", "role": "code"}, "worker"),
        ({"kind": "session"}, "worker"),
        ({"kind": "session", "resumed_from": "cc-abc"}, "reasoning"),
        ({"kind": "worker"}, None),
    ],
)
def test_old_runs_derive_the_kind_from_their_role(meta: dict, expected) -> None:
    from chassis.runs.schemas import RunMeta

    full = {
        "run_id": "S-1",
        "task": "x",
        "connection": "claude-pro",
        "model": "sonnet",
        "cwd": "/tmp",
        "status": "idle",
        "started_at": "2026-10-27T10:00:00Z",
        **meta,
    }
    assert session_kind_of(RunMeta.model_validate(full)) == expected


def test_the_effort_reaches_the_engine_as_a_session_setting(
    client: TestClient, fake_engine: FakeEngine, settings
) -> None:
    response = post(client, {"kind": "reasoning", "effort": "high"})
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["config_options"] == {"effort": "high"}
    config = fake_engine.start_calls[-1]
    assert config.effort == "high"
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in config.env


def test_default_effort_sets_no_variable(client: TestClient, fake_engine: FakeEngine) -> None:
    response = post(client, {"kind": "reasoning", "effort": "default"})
    assert response.status_code == 200
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in fake_engine.start_calls[-1].env


def test_an_unknown_claude_level_is_a_400(client: TestClient) -> None:
    response = post(client, {"kind": "reasoning", "effort": "highish"})
    assert response.status_code == 400
    assert "unknown effort level" in response.json()["detail"]


def test_a_worker_keeps_the_memory_tools_and_gets_the_chassis_tools(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    post(client, {"kind": "worker"})
    config = fake_engine.start_calls[-1]
    assert config.kind == "worker"
    # A worker has the channel and checkpoint tools.
    assert set(config.mcp_servers) == {"chassis"}
    assert config.write_roots is None
    assert config.protected_paths  # memory files still go through the memory tools
    assert {p.name for p in config.protected_paths} == {"memory", "context"}


def test_a_reasoning_session_gets_the_guard_and_the_prompt(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    post(client, {"kind": "reasoning"})
    config = fake_engine.start_calls[-1]
    assert config.kind == "reasoning"
    assert config.system_prompt_append
    assert config.write_roots is not None
    assert "chassis" in config.mcp_servers
