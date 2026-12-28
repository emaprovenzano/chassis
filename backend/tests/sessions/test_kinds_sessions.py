"""Session kinds: orchestrator prompt, chassis tools per kind."""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, create_session

from chassis import prompts
from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.sessions.launch import _strip_frontmatter

ORCHESTRATOR = _strip_frontmatter(prompts.load("orchestrator"))


@pytest.fixture()
def role_client(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> TestClient:
    # A real start asks the agents for their lists: no read does it any more.
    catalog.refresh_models()
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as client:
        yield client


def test_reasoning_session_uses_the_prompt_and_tools(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    summary = create_session(role_client, connection=None, kind="reasoning")
    assert summary["connection"] == "claude-pro"
    assert summary["model"] == "claude-opus-5-5"

    config = fake_engine.start_calls[-1]
    assert config.model == "claude-opus-5-5"
    assert config.system_prompt_append == ORCHESTRATOR
    assert set(config.mcp_servers) == {"chassis"}
    assert config.write_roots is not None
    assert config.write_roots[0].name == "demo-notes"


def test_every_new_session_carries_the_context_block(
    role_client: TestClient, fake_engine: FakeEngine, settings: Settings
) -> None:
    (settings.meta_dir / "memory").mkdir(exist_ok=True)
    (settings.meta_dir / "memory" / "MEMORY.md").write_text(
        "# Memory index\n\nINDEX-ROW\n", encoding="utf-8", newline="\n"
    )
    (settings.meta_dir / "memory" / "todo.md").write_text(
        "## Doing\n\n- [P1] T-9 in progress\n\n## Next\n", encoding="utf-8", newline="\n"
    )
    create_session(role_client, connection=None, kind="reasoning")
    reasoning = fake_engine.start_calls[-1].context_block
    create_session(role_client, connection=None, kind="worker")
    worker = fake_engine.start_calls[-1].context_block
    assert reasoning and "INDEX-ROW" in reasoning and "T-9 in progress" in reasoning
    assert worker and "INDEX-ROW" in worker and "T-9" not in worker


def test_a_session_gets_the_cli_endpoint_token_and_kind_in_its_env(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    create_session(role_client, connection=None, kind="worker")
    env = fake_engine.start_calls[-1].env
    assert env["CHASSIS_CLI_URL"].endswith("/cli") and "/mcp/" in env["CHASSIS_CLI_URL"]
    assert env["CHASSIS_CLI_TOKEN"] and env["CHASSIS_CLI_KIND"] == "worker"


def test_the_only_write_root_of_a_lead_is_the_project_memory_folder(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    """The agent's own config folder holds hooks and settings: editing it asks."""
    create_session(role_client, connection="claude-pro", model="claude-opus-5-5", kind="reasoning")
    roots = fake_engine.start_calls[-1].write_roots
    assert [root.name for root in roots] == ["demo-notes"]


def test_worker_without_a_choice_takes_the_first_one(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    """No per-kind default; the first enabled model of the first connection."""
    summary = create_session(role_client, connection=None, kind="worker")
    assert summary["connection"] == "claude-pro"
    assert summary["model"] == "claude-opus-5-5"
    assert summary["session_kind"] == "worker"
    config = fake_engine.start_calls[-1]
    assert config.system_prompt_append is None
    assert config.write_roots is None
    # A worker keeps the memory tools and gets the channel/checkpoint ones.
    assert set(config.mcp_servers) == {"chassis"}


def test_explicit_connection_and_model_win(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    summary = create_session(
        role_client, connection="deepseek", model="deepseek-v4-flash", kind="reasoning"
    )
    assert summary["connection"] == "deepseek"
    assert fake_engine.start_calls[-1].system_prompt_append == ORCHESTRATOR


def test_connection_only_takes_the_first_model_of_that_connection(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    """The connection has no default model; its first enabled one is the fallback."""
    summary = create_session(role_client, connection="deepseek", kind="worker")
    assert summary["model"] == "deepseek-v4-flash"


def test_a_session_without_a_kind_is_a_worker(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    summary = create_session(role_client)
    assert summary["session_kind"] == "worker"
    config = fake_engine.start_calls[-1]
    assert config.system_prompt_append is None
    assert set(config.mcp_servers) == {"chassis"}  # channel tools


def test_an_unknown_kind_is_rejected(role_client: TestClient) -> None:
    response = role_client.post("/api/sessions", json={"kind": "chef"})
    assert response.status_code == 422


def test_orchestrator_session_starts_without_a_meta_prompt_file(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as client:
        response = client.post("/api/sessions", json={"kind": "reasoning"})
    assert response.status_code == 200
    assert Path(settings.meta_dir / "prompts" / "orchestrator.md").exists() is False
    assert fake_engine.start_calls[-1].system_prompt_append


def test_every_session_gets_the_user_memory_guard_whatever_its_kind(
    role_client: TestClient, fake_engine: FakeEngine
) -> None:
    from chassis.core import userdirs

    for kind in ("reasoning", "worker"):
        create_session(role_client, connection=None, kind=kind)
        config = fake_engine.start_calls[-1]
        assert config.user_memory_dir == userdirs.user_memory_dir(), kind
    plain = create_session(role_client, connection="claude-pro", model="claude-sonnet-5-5")
    assert plain["session_kind"] == "worker"
    assert fake_engine.start_calls[-1].user_memory_dir == userdirs.user_memory_dir()
