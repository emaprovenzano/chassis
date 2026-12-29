"""App-level settings in ``config.toml`` and this project's badge colour.

The model of every session kind was served here until S-00042, 7a: the user picks the model in the
form every time, so ``/api/settings`` carries the appearance only. What is checked here is the
colours: defaults, the project's file as a one-time default, and the round trips.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.appearance import SettingsStore
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import tomlfile, userdirs
from chassis.core.config import Settings
from chassis.memory import autosync, backup
from chassis.sessions.constants import CLOSE_IDLE_S

TOKEN = "roles-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8767
BASE_URL = f"http://127.0.0.1:{PORT}"


class Scheduled:
    """Stands in for ``AutoPush``: keeps what was scheduled, starts no timer."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, str, str | None]] = []

    def schedule(
        self,
        directory: Path,
        lock_path: Path | None = None,
        remote: str = "",
        branch: str | None = None,
    ) -> None:
        self.calls.append((directory, remote, branch))


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture()
def meta_dir(tmp_path: Path) -> Path:
    path = tmp_path / "p" / ".chassis"
    path.mkdir(parents=True)
    (path / "chassis.toml").write_text(
        '# project\nname = "demo"\n\n[project]\nid = "test-appearance-1"\n'
        '\n[models.code]\nconnection = "claude-pro"\nmodel = "haiku"\n',
        encoding="utf-8",
        newline="\n",
    )
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-qm", "init"], check=True)
    return path


@pytest.fixture()
def scheduled(monkeypatch: pytest.MonkeyPatch) -> Scheduled:
    scheduled = Scheduled()
    monkeypatch.setattr(autosync, "AUTO", scheduled)
    return scheduled


@pytest.fixture()
def catalog(tmp_path: Path) -> ConnectionCatalog:
    return ConnectionCatalog(tmp_path / "none.toml")


@pytest.fixture()
def client(meta_dir: Path, catalog: ConnectionCatalog, scheduled: Scheduled) -> TestClient:
    settings = Settings(
        root=meta_dir.parent,
        port=PORT,
        meta_dir=meta_dir,
        connections_file=catalog.connections_file,
        token=TOKEN,
    )
    return TestClient(create_app(settings, catalog=catalog), headers=AUTH, base_url=BASE_URL)


def test_settings_carry_no_models_any_more(tmp_path: Path, catalog: ConnectionCatalog) -> None:
    """7a: there is no default model to read, and a leftover table is not served."""
    body = SettingsStore(tmp_path, None).get()
    assert set(body.model_dump()) == {"appearance", "idle_close_s"}


def test_a_leftover_models_table_is_ignored(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert "models" not in response.json()
    # and sending one is not an error, it is simply not part of the settings
    body = {"models": {"reasoning": {"connection": "claude-pro", "model": "sonnet"}}}
    assert client.put("/api/settings", json=body).status_code == 200
    assert "models" not in client.get("/api/settings").json()


def test_settings_carry_the_idle_close_times_of_the_server(client: TestClient) -> None:
    """The sidebar moves a session to Recenti when the server closes it: one source, the backend."""
    assert client.get("/api/settings").json()["idle_close_s"] == {
        "orchestrator": CLOSE_IDLE_S["reasoning"],
        "worker": CLOSE_IDLE_S["worker"],
    }


def test_appearance_defaults(client: TestClient) -> None:
    colors = client.get("/api/settings").json()["appearance"]["connection_colors"]
    assert colors == {"claude-code": "#d49a68", "deepseek": "#6f94f2"}


def test_appearance_round_trip_keeps_other_keys(client: TestClient, meta_dir: Path) -> None:
    body = {"appearance": {"connection_colors": {"deepseek": "#AABBCC", "other": "#010203"}}}
    response = client.put("/api/settings", json=body)
    assert response.status_code == 200, response.text
    colors = response.json()["appearance"]["connection_colors"]
    assert colors == {"claude-code": "#d49a68", "deepseek": "#aabbcc", "other": "#010203"}

    text = (meta_dir / "chassis.toml").read_text(encoding="utf-8")
    data = tomllib.loads(text)
    assert data["name"] == "demo"
    # an appearance write leaves the project's file alone: it is app-level
    assert data["models"]["code"] == {"connection": "claude-pro", "model": "haiku"}
    assert "appearance" not in data
    app = tomllib.loads((userdirs.config_dir() / "config.toml").read_text(encoding="utf-8"))
    assert app["appearance"]["connection_colors"]["deepseek"] == "#aabbcc"

    # a second, partial update keeps the others
    partial = {"appearance": {"connection_colors": {"claude-pro": "#000000"}}}
    again = client.put("/api/settings", json=partial).json()
    assert again["appearance"]["connection_colors"]["deepseek"] == "#aabbcc"
    assert again["appearance"]["connection_colors"]["claude-pro"] == "#000000"
    app_text = (userdirs.config_dir() / "config.toml").read_text(encoding="utf-8")
    assert app_text.count("[appearance.connection_colors]") == 1
    assert "# project" in text


@pytest.mark.parametrize("color", ["red", "#fff", "#12345g", "123456", "#1234567"])
def test_appearance_rejects_bad_hex(client: TestClient, meta_dir: Path, color: str) -> None:
    before = (meta_dir / "chassis.toml").read_text(encoding="utf-8")
    body = {"appearance": {"connection_colors": {"deepseek": color}}}
    assert client.put("/api/settings", json=body).status_code == 422
    assert (meta_dir / "chassis.toml").read_text(encoding="utf-8") == before


def test_changing_the_project_color_commits_and_asks_the_backup(
    client: TestClient,
    meta_dir: Path,
    scheduled: Scheduled,
    tmp_path: Path,
) -> None:
    remote = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    config_dir = userdirs.config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    tomlfile.update(config_dir, config_dir / "config.toml", {"memory": {"backup": str(remote)}})
    scheduled.calls.clear()
    head = git(meta_dir, "rev-parse", "HEAD").strip()
    body = {"appearance": {"project_color": "#AA00FF"}}

    response = client.put("/api/settings", json=body)

    assert response.status_code == 200
    after = git(meta_dir, "rev-parse", "HEAD").strip()
    assert after != head
    assert git(meta_dir, "log", "-1", "--format=%s").strip() == "chassis: project settings"
    assert 'project_color = "#aa00ff"' in git(meta_dir, "show", "HEAD:chassis.toml")
    assert scheduled.calls == [
        (
            meta_dir.resolve(),
            backup.BACKUP_REMOTE,
            backup.project_branch("test-appearance-1"),
        )
    ]

    scheduled.calls.clear()
    again = client.put("/api/settings", json=body)

    assert again.status_code == 200
    assert git(meta_dir, "rev-parse", "HEAD").strip() == after
    assert scheduled.calls == []


def test_project_color_lives_in_chassis_toml_and_keeps_the_rest(
    client: TestClient, meta_dir: Path
) -> None:
    body = {"appearance": {"project_color": "#AA00FF"}}
    response = client.put("/api/settings", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["appearance"]["project_color"] == "#aa00ff"

    data = tomllib.loads((meta_dir / "chassis.toml").read_text(encoding="utf-8"))
    assert data["appearance"]["project_color"] == "#aa00ff"
    assert data["name"] == "demo" and "models" in data
    assert (
        client.put("/api/settings", json={"appearance": {"project_color": "red"}}).status_code
        == 422
    )
    # connection colours are app-level and untouched by it
    again = client.get("/api/settings").json()["appearance"]
    assert again["connection_colors"]["claude-code"] == "#d49a68"
