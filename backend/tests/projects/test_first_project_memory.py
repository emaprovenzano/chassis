"""A folder that already has a hand-made memory: the plan, add and the chosen memory."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.connections.catalog import ConnectionCatalog
from chassis.core import discovery, tomlfile
from chassis.core.auth import CodeStore
from chassis.core.config import AppSettings
from chassis.core.security import hash_token
from chassis.init import init_project
from chassis.init import plan as init_plan
from chassis.memory import autosync, backup
from chassis.memory.repository import MemoryStore
from chassis.projects.hub import Hub
from chassis.projects.repository import ProjectRegistry
from chassis.server import create_server_app
from chassis.usage.service import UsageService

PORT = 8793
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "test-first-project-token"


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


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    monkeypatch.setattr(autosync, "AUTO", Scheduled())
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Path.home() on Windows


@pytest.fixture()
def stack(tmp_path: Path):  # noqa: ANN201
    settings = AppSettings(port=PORT, claude_dir=tmp_path / "claude", token_hash=hash_token(TOKEN))
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    usage = UsageService(
        catalog,
        statusline_file=settings.statusline_file,
        store_file=settings.state_dir / "usage.json",
    )
    registry = ProjectRegistry(settings.config_dir / "projects.toml")
    hub = Hub(settings, registry, catalog, usage)
    app = create_server_app(settings, hub)
    return app, settings, registry, hub


@pytest.fixture()
def client(stack):  # noqa: ANN001
    anon = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    code = CodeStore(stack[1].state_dir).issue()
    response = anon.get(f"/?code={code}")
    assert response.status_code == 303
    return anon


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout


def git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def hand_made(folder: Path) -> Path:
    """A folder whose ``.chassis/`` is its own git repo with commits and no ``chassis.toml``."""
    git_repo(folder)
    meta = folder / ".chassis"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "project.md").write_text(
        "Hand-made vision.\n", encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "notes.md").write_text("- A fact [stated]\n", encoding="utf-8", newline="\n")
    git(meta, "init", "-q")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "hand-made memory")
    return meta


def files_of(root: Path) -> dict[str, bytes]:
    """Every file under *root* outside its git internals, byte for byte."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def backup_memory(tmp_path: Path, name: str = "shop") -> tuple[str, Path]:
    """A project memory with content on its branch of a new bare backup repository."""
    source = git_repo(tmp_path / "backup-src" / name)
    init_project(source, new_repo=True)
    meta = source / ".chassis"
    (meta / "memory" / "project.md").write_text("Imported vision.\n", encoding="utf-8")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "vision")
    ident = discovery.project_id(source)
    assert ident is not None
    remote = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git(meta, "push", "-q", str(remote), f"HEAD:refs/heads/{backup.project_branch(ident)}")
    return ident, remote


def test_the_plan_says_whether_a_folder_has_a_memory(client: TestClient, tmp_path: Path) -> None:
    plain = git_repo(tmp_path / "work" / "plain")
    planned = client.post("/api/projects/init-plan", json={"path": str(plain)}).json()
    assert planned["repair"] is False
    assert planned["has_memory"] is False
    assert planned["memory_has_content"] is False

    empty = git_repo(tmp_path / "work" / "empty")
    (empty / ".chassis").mkdir()
    planned = client.post("/api/projects/init-plan", json={"path": str(empty)}).json()
    assert planned["repair"] is False
    assert planned["has_memory"] is False
    assert planned["memory_has_content"] is False

    folder = tmp_path / "work" / "hand"
    hand_made(folder)
    planned = client.post("/api/projects/init-plan", json={"path": str(folder)}).json()
    assert planned["repair"] is False
    assert planned["has_memory"] is True
    assert planned["memory_has_content"] is True


def test_add_keeps_a_hand_made_memory_and_commits_its_settings(
    client: TestClient, tmp_path: Path
) -> None:
    folder = tmp_path / "work" / "demo"
    meta = hand_made(folder)
    before = files_of(folder)
    head = git(meta, "rev-parse", "HEAD").strip()

    response = client.post("/api/projects", json={"trusted": True, "path": str(folder)})

    assert response.status_code == 201
    after = files_of(folder)
    assert {path: after.get(path) for path in before} == before
    assert "chassis.toml" in git(meta, "ls-files").splitlines()
    assert git(meta, "status", "--porcelain") == ""
    subjects = git(meta, "log", f"{head}..HEAD", "--format=%s").splitlines()
    assert "chassis: project settings" in subjects
    assert all("external edit" not in subject for subject in subjects)
    assert MemoryStore(meta).capture_external().committed == []


def test_add_with_a_chosen_memory_needs_confirmation_and_keeps_the_hand_made_one(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    _, settings, registry, _ = stack
    ident, remote = backup_memory(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = tmp_path / "work" / "demo"
    meta = hand_made(folder)
    before = files_of(folder)
    body = {"trusted": True, "path": str(folder), "restore": f"project/{ident}"}

    refused = client.post("/api/projects", json=body)

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "memory_has_content"
    assert client.get("/api/projects").json() == []
    assert files_of(folder) == before
    assert not (meta / "chassis.toml").exists()

    done = client.post("/api/projects", json={**body, "confirm": True})

    assert done.status_code == 201
    card = done.json()
    assert registry.get(card["id"]).memory_id == ident
    assert (meta / "memory" / "project.md").read_text(encoding="utf-8") == "Imported vision.\n"
    kept = git(meta, "branch", "--list", "before-import-*").strip()
    assert kept.startswith("before-import-")
    assert "Hand-made vision." in git(meta, "show", f"{kept}:memory/project.md")
