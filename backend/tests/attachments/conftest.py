"""Fixtures for the attachments tests: a temp project and a test client."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings

TOKEN = "attachments-test-token"
PORT = 8767
BASE_URL = f"http://127.0.0.1:{PORT}"
AUTH = {"x-chassis-token": TOKEN}

CONNECTIONS_TOML = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"
"""


@pytest.fixture()
def project_root(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    meta_dir = root / "demo-notes"
    meta_dir.mkdir(parents=True)
    (meta_dir / "chassis.toml").write_text(
        'name = "chassis"\n\n[project]\nid = "test-att-0001"\n',
        encoding="utf-8",
        newline="\n",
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
def client(settings: Settings, catalog: ConnectionCatalog) -> Iterator[TestClient]:
    app = create_app(settings, catalog=catalog)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client
