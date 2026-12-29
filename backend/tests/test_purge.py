"""``chassis purge`` in a temporary home: what goes, what stays, and the confirmations (§27)."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import pytest

from chassis.commands import purge
from chassis.connections import keyring_store
from chassis.core import discovery, tomlfile, userdirs
from chassis.init import init_project
from chassis.init import plan as init_plan
from chassis.memory import backup
from chassis.projects.repository import ProjectRegistry


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    for var, sub in (
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_STATE_HOME", ".local/state"),
        ("XDG_DATA_HOME", ".local/share"),
    ):
        monkeypatch.setenv(var, str(home / sub))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    monkeypatch.setattr(purge.launcher, "stop", lambda force=False: 0)
    monkeypatch.setattr(purge.sys.stdin, "isatty", lambda: False)
    # what must survive: the agents' own folders
    for agent in (".claude", ".codex"):
        (home / agent).mkdir(parents=True)
        (home / agent / "login.json").write_text("{}", encoding="utf-8")
    config = userdirs.config_dir()
    memory = userdirs.user_memory_dir()
    memory.mkdir(parents=True)
    git(memory, "init", "-q")
    (memory / "me.md").write_text("me\n", encoding="utf-8")
    git(memory, "add", ".")
    git(memory, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    (userdirs.state_dir()).mkdir(parents=True)
    (userdirs.data_dir() / "agents").mkdir(parents=True)
    bare = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    (config / "config.toml").write_text(f"[memory]\nbackup = '{bare}'\n", encoding="utf-8")
    return home


def make_project(home: Path, name: str) -> Path:
    root = home / "work" / name
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "src.py").write_text("print(1)\n", encoding="utf-8")
    init_project(root)
    ProjectRegistry(userdirs.projects_file()).add(root)
    return root


def back_up(*roots: Path) -> None:
    config = tomlfile.read(userdirs.config_dir() / "config.toml")
    url = userdirs.memory_settings(config)["backup"]
    items = [backup.Store(backup.USER_BRANCH, userdirs.user_memory_dir(), None, "user")]
    for root in roots:
        ident = discovery.project_id(root)
        assert ident
        items.append(backup.Store(backup.project_branch(ident), root / ".chassis", None, root.name))
    rows = backup.push_all(items, url, userdirs.state_dir())
    assert all(row["ok"] for row in rows), rows


def args(**kwargs: bool) -> argparse.Namespace:
    return argparse.Namespace(**{"dry_run": False, "yes": False, "force": False, **kwargs})


@pytest.fixture()
def two(home: Path) -> tuple[Path, Path]:
    first, second = make_project(home, "one"), make_project(home, "two")
    back_up(first)  # user memory and "one" are backed up, "two" is not
    return first, second


def test_dry_run_lists_everything_and_deletes_nothing(
    two: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert purge.run(args(dry_run=True)) == 0
    text = capsys.readouterr()
    out = text.out + text.err
    assert str(userdirs.config_dir()) in out and "project one" in out and "project two" in out
    assert "backed up 20" in out  # the user memory and project one
    assert "project two" in out and "NOT backed up" in out
    assert purge.LOST_LINE in out and "chassis mem push" in out
    assert userdirs.config_dir().exists() and (two[0] / ".chassis").exists()


def test_without_a_terminal_or_flags_nothing_is_applied(
    two: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert purge.run(args()) == 1
    assert "not applied" in capsys.readouterr().err
    assert userdirs.config_dir().exists()


def test_yes_is_refused_while_a_memory_is_not_backed_up(
    two: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert purge.run(args(yes=True)) == 1
    assert "not backed up" in capsys.readouterr().err
    assert (two[1] / ".chassis").exists()


def test_a_wrong_word_at_the_prompt_applies_nothing(
    two: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(purge.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")
    assert purge.run(args()) == 1
    assert userdirs.config_dir().exists()


def assert_purged(home: Path, *roots: Path) -> None:
    for folder in userdirs.chassis_dirs():
        assert not folder.exists()
    assert (home / ".claude" / "login.json").exists() and (home / ".codex" / "login.json").exists()
    for root in roots:
        assert (root / "src.py").read_text(encoding="utf-8") == "print(1)\n"
        assert (root / ".git").is_dir() and not (root / ".chassis").exists()
        assert not (root / ".mcp.json").exists() and not (root / "CLAUDE.md").exists()
        exclude = (root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        assert "chassis:begin" not in exclude


def test_a_full_purge_keeps_agents_sources_and_git(
    home: Path, two: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert purge.run(args(yes=True, force=True)) == 0
    assert "uv tool uninstall chassis-ai" in capsys.readouterr().out
    assert_purged(home, *two)


def test_purge_continues_when_the_launcher_cannot_be_read_or_removed(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(dry_run: bool = False) -> list[str]:
        raise RuntimeError("powershell refused")

    monkeypatch.setattr(purge, "desktop_uninstall", fail)

    plan = purge.build_plan()
    assert plan.launcher == ["the launcher cannot be read: powershell refused"]

    capsys.readouterr()
    assert purge.run(args(yes=True, force=True)) == 0
    out = capsys.readouterr().out
    assert "the launcher cannot be read: powershell refused" in out
    assert "could not remove it: powershell refused" in out
    assert not userdirs.config_dir().exists()
    assert not userdirs.state_dir().exists()
    assert not userdirs.data_dir().exists()


def test_purge_lists_and_removes_the_launcher_on_any_system(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(purge.sys, "platform", "darwin")
    monkeypatch.setattr(
        purge, "desktop_uninstall", lambda dry_run=False: calls.append(dry_run) or ["launcher: x"]
    )

    plan = purge.build_plan()
    assert plan.launcher == ["launcher: x"]
    purge._apply(purge.Plan())  # noqa: SLF001
    assert calls == [True, False]
    assert "launcher" in capsys.readouterr().out


def test_yes_alone_is_enough_when_everything_is_backed_up(
    home: Path, two: tuple[Path, Path]
) -> None:
    back_up(*two)
    assert purge.run(args(yes=True)) == 0
    assert_purged(home, *two)


@pytest.fixture()
def keys(home: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Two connections with a key in the (fake, in-memory) keyring, one without."""
    monkeypatch.setenv(keyring_store.BACKEND_ENV, keyring_store.MEMORY)
    keyring_store.reset()
    (userdirs.config_dir() / "connections.toml").write_text(
        '[connections.gw]\nlabel = "G"\nharness = "claude-code"\nendpoint = "https://g.test/a"\n'
        '[connections.gw.secret]\nkeyring = "gw"\n'
        '[connections.other]\nlabel = "O"\nharness = "claude-code"\nendpoint = "https://o.test/a"\n'
        '[connections.other.secret]\nkeyring = "other"\n'
        '[connections.empty]\nlabel = "E"\nharness = "claude-code"\nendpoint = "https://e.test/a"\n'
        '[connections.empty.secret]\nkeyring = "empty"\n',
        encoding="utf-8",
    )
    keyring_store.set("gw", "secret-1")
    keyring_store.set("other", "secret-2")
    yield ["gw", "other"]
    keyring_store.reset()


def test_the_dry_run_lists_the_keyring_entries_and_warns_without_values(
    two: tuple[Path, Path], keys: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert purge.run(args(dry_run=True)) == 0
    out = capsys.readouterr()
    text = out.out + out.err
    assert "keyring: chassis/gw" in text and "keyring: chassis/other" in text
    assert "chassis/empty" not in text  # nothing stored under it
    assert purge.KEYS_LINE.format(count=2) in text
    assert "secret-1" not in text and "secret-2" not in text
    assert keyring_store.get("gw") == "secret-1"  # a dry run deletes nothing


def test_a_purge_deletes_the_keys_and_a_failure_is_a_warning(
    two: tuple[Path, Path],
    keys: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real_delete = keyring_store.delete

    def stubborn(name: str) -> bool:
        return False if name == "other" else real_delete(name)

    monkeypatch.setattr(keyring_store, "delete", stubborn)
    assert purge.run(args(yes=True, force=True)) == 0
    out = capsys.readouterr()
    assert "could not delete chassis/other" in out.err + out.out
    assert keyring_store.get("gw") is None  # deleted
    assert keyring_store.get("other") == "secret-2"  # refused: the rest went on
    assert not userdirs.config_dir().exists()
