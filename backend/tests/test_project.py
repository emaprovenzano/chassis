"""Unit tests for project metadata."""

from __future__ import annotations

from pathlib import Path

from chassis.core.config import Settings
from chassis.core.project import project_info, project_name


def test_name_comes_from_chassis_toml(tmp_path: Path) -> None:
    meta_dir = tmp_path / "anything-notes"
    meta_dir.mkdir()
    (meta_dir / "chassis.toml").write_text('name = "chassis"\n', encoding="utf-8", newline="\n")

    assert project_name(meta_dir) == "chassis"


def test_name_falls_back_to_plain_directory(tmp_path: Path) -> None:
    meta_dir = tmp_path / "state"
    meta_dir.mkdir()

    assert project_name(meta_dir) == "state"


def test_broken_toml_falls_back(tmp_path: Path) -> None:
    meta_dir = tmp_path / "demo-notes"
    meta_dir.mkdir()
    (meta_dir / "chassis.toml").write_text("name = [", encoding="utf-8", newline="\n")

    assert project_name(meta_dir) == "demo-notes"


def test_project_info_payload(tmp_path: Path) -> None:
    meta_dir = tmp_path / "demo-notes"
    meta_dir.mkdir()
    (meta_dir / "chassis.toml").write_text(
        '[project]\nid = "test-proj-info1"\n', encoding="utf-8", newline="\n"
    )

    info = project_info(Settings(root=tmp_path, meta_dir=meta_dir))

    assert info == {
        "name": tmp_path.name,
        "root": str(tmp_path),
        "meta_dir": str(meta_dir),
        "meta_path": "demo-notes",
        "repos": [],
    }


def test_project_info_lists_git_repos_and_meta_path_outside_a_root(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "api" / ".git").mkdir(parents=True)
    (root / "web").mkdir()
    elsewhere = tmp_path / "elsewhere-notes"
    elsewhere.mkdir()
    (elsewhere / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-proj-info2"\n', encoding="utf-8", newline="\n"
    )
    info = project_info(Settings(root=root, meta_dir=elsewhere))

    assert info["repos"] == [".", "api"]
    assert info["meta_path"] == str((tmp_path / "elsewhere-notes").resolve())


def test_project_named_after_the_root_when_meta_is_not_named_p_meta(tmp_path: Path) -> None:
    meta_dir = tmp_path / "shop" / ".chassis" / "meta"
    meta_dir.mkdir(parents=True)

    assert project_name(meta_dir, tmp_path / "shop") == "shop"
