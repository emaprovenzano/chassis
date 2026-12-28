"""The project's machine state: it follows the folder, and deinit never deletes it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.core.discovery import state_dir_for
from chassis.init import deinit_project, init_project
from chassis.init import plan as init_plan


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Path.home() on Windows
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())


def repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        [
            "git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-q", "--allow-empty", "-m", "x",
        ],
        check=True,
    )  # fmt: skip
    return path


def test_state_follows_the_project_when_the_folder_moves(tmp_path: Path) -> None:
    root = repo(tmp_path / "shop")
    init_project(root)
    state = state_dir_for(root)
    state.mkdir(parents=True)
    (state / "staging.sqlite").write_bytes(b"queued")

    moved = tmp_path / "elsewhere" / "shop"
    moved.parent.mkdir()
    root.rename(moved)

    assert state_dir_for(moved) == state
    assert (state_dir_for(moved) / "staging.sqlite").read_bytes() == b"queued"


def test_deinit_never_deletes_the_meta_or_the_state(tmp_path: Path) -> None:
    root = repo(tmp_path / "shop")
    plan = init_project(root)
    state = state_dir_for(root)
    state.mkdir(parents=True)
    (state / "keep").write_text("x", encoding="utf-8", newline="\n")

    out = deinit_project(root)

    assert (root / ".chassis" / "memory" / "MEMORY.md").exists() and (state / "keep").exists()
    kept = {s.path for s in out.steps if s.action == "keep"}
    assert root / ".chassis" in kept and state in kept and plan.pid in str(state)
