"""Fixtures for the sessions tests: temp project, fake connection and fake engine."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, PORT, TOKEN

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager

CONNECTIONS_TOML = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"
endpoint = "https://api.deepseek.com/anthropic"
secret = { ANTHROPIC_AUTH_TOKEN = "GATEWAY_KEY" }

[connections.broken]
label = "Broken"
harness = "claude-code"
enabled = true
models = ["m"]
default_model = "m"
secret = { ANTHROPIC_AUTH_TOKEN = "MISSING_VAR" }

[connections.effortful]
label = "Effortful"
harness = "claude-code"
enabled = true
models = ["m-effort"]
efforts = { "m-effort" = ["low", "medium", "high"] }
"""


@pytest.fixture()
def project_root(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    meta_dir = root / "demo-notes"
    meta_dir.mkdir(parents=True)
    (meta_dir / "chassis.toml").write_text(
        'name = "chassis"\n\n[project]\nid = "test-sess-0001"\n', encoding="utf-8", newline="\n"
    )
    return root


@pytest.fixture()
def connections_file(tmp_path: Path) -> Path:
    path = tmp_path / "connections.toml"
    path.write_text(CONNECTIONS_TOML, encoding="utf-8", newline="\n")
    return path


@pytest.fixture()
def settings(project_root: Path, connections_file: Path) -> Settings:
    return Settings(
        root=project_root,
        port=PORT,
        meta_dir=project_root / "demo-notes",
        state_dir=project_root / ".chassis",
        connections_file=connections_file,
        token=TOKEN,
    )


@pytest.fixture()
def catalog(settings: Settings) -> ConnectionCatalog:
    return ConnectionCatalog(settings.connections_file)


@pytest.fixture()
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture()
def manager(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> SessionManager:
    return SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=fake_engine,
    )


@pytest.fixture()
def client(
    settings: Settings, catalog: ConnectionCatalog, manager: SessionManager
) -> Iterator[TestClient]:
    app = create_app(settings, catalog=catalog, session_manager=manager)
    # The context manager keeps one event loop alive for the whole test so
    # session background tasks survive across requests.
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client
