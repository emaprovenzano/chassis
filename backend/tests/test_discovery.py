"""Root discovery, user dirs and user config."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from chassis.core import userdirs
from chassis.core.discovery import (
    META_LINK,
    NOT_A_PROJECT,
    DiscoveryError,
    discover_root,
    linked_meta,
    resolve_meta,
)


def _project(root: Path) -> Path:
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text('name = "p"\n', encoding="utf-8", newline="\n")
    return root


def test_flag_wins_over_env_and_cwd(tmp_path: Path) -> None:
    flag, env = tmp_path / "flag", tmp_path / "env"
    flag.mkdir()
    assert discover_root(flag, {"CHASSIS_ROOT": str(env)}, tmp_path) == flag.resolve()


def test_env_wins_over_cwd(tmp_path: Path) -> None:
    env = tmp_path / "env"
    _project(tmp_path / "proj")
    assert discover_root(None, {"CHASSIS_ROOT": str(env)}, tmp_path / "proj") == env.resolve()


def test_root_found_walking_up_by_the_chassis_toml_only(tmp_path: Path) -> None:
    root = _project(tmp_path / "proj")
    deep = root / "a" / "b"
    deep.mkdir(parents=True)
    assert discover_root(None, {}, deep) == root.resolve()
    assert resolve_meta(root) == (root / ".chassis").resolve()


def test_a_folder_with_only_a_meta_child_is_not_a_project(tmp_path: Path) -> None:
    meta = tmp_path / "proj" / "x-notes"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text('name = "p"\n', encoding="utf-8", newline="\n")
    deep = tmp_path / "proj" / "src"
    deep.mkdir()
    with pytest.raises(DiscoveryError) as exc:
        discover_root(None, {}, deep)
    assert str(exc.value) == NOT_A_PROJECT


def test_a_meta_key_in_chassis_toml_is_ignored(tmp_path: Path) -> None:
    (tmp_path / ".chassis").mkdir()
    (tmp_path / ".chassis" / "chassis.toml").write_text(
        'meta = "../elsewhere"\nname = "p"\n', encoding="utf-8", newline="\n"
    )
    assert discover_root(None, {}, tmp_path) == tmp_path.resolve()
    assert resolve_meta(tmp_path) == (tmp_path / ".chassis").resolve()


def test_not_a_project(tmp_path: Path) -> None:
    with pytest.raises(DiscoveryError, match="run: chassis init") as exc:
        discover_root(None, {}, tmp_path)
    assert str(exc.value) == NOT_A_PROJECT


def test_xdg_dirs_are_respected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert userdirs.config_dir() == tmp_path / "cfg" / "chassis"
    assert userdirs.state_dir() == tmp_path / "state" / "chassis"


@pytest.mark.skipif(sys.platform != "linux", reason="the ~/.config default is the Linux one")
def test_linux_default_dirs_are_under_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    assert userdirs.config_dir() == tmp_path / "home" / ".config" / "chassis"
    assert userdirs.state_dir() == tmp_path / "home" / ".local" / "state" / "chassis"


def test_default_folders_per_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS follows Linux (``~/.config``); Windows uses the platform folders."""
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.delenv("XDG_STATE_HOME")
    if sys.platform == "win32":
        from platformdirs import user_config_path

        assert userdirs.config_dir() == user_config_path("chassis", appauthor=False)
        assert userdirs.state_dir() == userdirs.config_dir() / "state"
    else:
        assert userdirs.config_dir() == Path.home() / ".config" / "chassis"
        assert userdirs.state_dir() == Path.home() / ".local" / "state" / "chassis"


def test_user_name_and_statusline_from_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert userdirs.statusline_file() is None
    assert userdirs.user_name()
    (tmp_path / "chassis").mkdir()
    (tmp_path / "chassis" / "config.toml").write_text(
        '[user]\nname = "Ada"\n[usage]\nstatusline_file = "/x/limits"\n',
        encoding="utf-8",
        newline="\n",
    )
    assert userdirs.user_name() == "Ada"
    assert userdirs.statusline_file() == Path("/x/limits")


def test_the_statusline_file_is_read_only_when_configured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from chassis.core.config import AppSettings

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert AppSettings().statusline_file is None
    (tmp_path / "chassis").mkdir()
    (tmp_path / "chassis" / "config.toml").write_text(
        '[usage]\nstatusline_file = "/x/limits"\n', encoding="utf-8", newline="\n"
    )
    assert AppSettings().statusline_file == Path("/x/limits")


def test_claude_dir_is_the_connections_then_the_variable_then_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert userdirs.claude_dir() == Path.home() / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "env"))
    assert userdirs.claude_dir() == tmp_path / "env"
    assert userdirs.claude_dir(str(tmp_path / "own")) == tmp_path / "own"


def test_a_chassis_link_to_an_outside_folder_is_refused(tmp_path: Path) -> None:
    other = _project(tmp_path / "other" / "victim")
    root = tmp_path / "clone"
    root.mkdir()
    (root / ".chassis").symlink_to(other / ".chassis")

    assert linked_meta(root) is True
    with pytest.raises(DiscoveryError) as caught:
        resolve_meta(root)
    assert caught.value.code == "META_LINK"
    assert str(caught.value) == META_LINK


def test_a_chassis_link_to_an_outside_folder_without_a_chassis_toml_is_refused(
    tmp_path: Path,
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    root = tmp_path / "clone"
    root.mkdir()
    (root / ".chassis").symlink_to(empty)

    assert linked_meta(root) is True
    with pytest.raises(DiscoveryError) as caught:
        resolve_meta(root)
    assert caught.value.code == "META_LINK"


def test_a_chassis_link_to_a_folder_inside_the_root_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "clone"
    inside = root / "inside"
    inside.mkdir(parents=True)
    (root / ".chassis").symlink_to(inside)

    assert linked_meta(root) is True
    with pytest.raises(DiscoveryError) as caught:
        resolve_meta(root)
    assert caught.value.code == "META_LINK"


def test_a_real_or_missing_chassis_is_not_a_link(tmp_path: Path) -> None:
    real = _project(tmp_path / "real")
    missing = tmp_path / "missing"
    missing.mkdir()

    assert linked_meta(real) is False
    assert linked_meta(missing) is False


@pytest.mark.parametrize("name", ["memory", "context"])
def test_a_linked_memory_or_context_folder_is_refused(name: str, tmp_path: Path) -> None:
    other = _project(tmp_path / "other")
    (other / ".chassis" / name).mkdir()
    root = _project(tmp_path / "clone")
    (root / ".chassis" / name).symlink_to(other / ".chassis" / name)

    assert linked_meta(root) is True
    with pytest.raises(DiscoveryError) as caught:
        resolve_meta(root)
    assert caught.value.code == "META_LINK"
    assert str(caught.value) == META_LINK


def test_a_memory_or_context_folder_resolving_outside_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = _project(tmp_path / "clone")
    (root / ".chassis" / "memory").symlink_to(outside)

    assert linked_meta(root) is True
