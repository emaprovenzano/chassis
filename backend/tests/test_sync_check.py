"""Push to a git remote, the first-run questions, `chassis memory check`, `[defaults.git]`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis import cli
from chassis.commands import server as server_cmd
from chassis.core import tomlfile, userdirs
from chassis.init import onboarding
from chassis.init import plan as init_plan
from chassis.memory import sync
from chassis.memory.usermem import UserMemory


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def bare(path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "--bare", str(path)], check=True)
    return path


def project(tmp_path: Path) -> Path:
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert cli.main(["init", str(root), "--yes"]) == 0
    return root


def test_no_remote_means_no_count_and_a_clear_push_error(tmp_path: Path) -> None:
    user = UserMemory.default()
    user.ensure()
    assert sync.status(user.directory) == {
        "repo": True,
        "remote": "",
        "unpushed": None,
        "diverged": None,
        "auto_error": None,
    }
    assert sync.push(user.directory) == {"ok": False, "error": "no remote"}


def test_push_both_stores_to_local_bare_repos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(tmp_path)
    user = UserMemory.default()
    meta = root / ".chassis"
    onboarding.set_remote(str(bare(tmp_path / "user.git")))
    sync.set_remote(meta, str(bare(tmp_path / "project.git")))
    assert sync.unpushed(user.directory) == 1 and sync.unpushed(meta) == 1

    code = cli.main(["mem", "push", "--root", str(root)])

    assert code == 0
    out = capsys.readouterr().out
    assert "memory pushed" in out and "not pushed" not in out
    assert sync.unpushed(user.directory) == 0 and sync.unpushed(meta) == 0
    pushed = git(tmp_path / "user.git", "log", "main", "--format=%s", "-1")
    assert pushed == "chassis: init user memory"

    # a new commit shows up as "not pushed"; --user pushes only the user store
    version = user.store.read("profile.md")["version"]
    user.store.append("profile.md", "- new fact [stated]", version)
    assert sync.unpushed(user.directory) == 1 and sync.unpushed(meta) == 0
    assert cli.main(["mem", "push", "--user"]) == 0
    assert sync.unpushed(user.directory) == 0


def test_a_failed_push_is_reported_and_never_blocks_a_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    user = UserMemory.default()
    user.ensure()
    onboarding.set_remote(str(tmp_path / "does-not-exist.git"))

    assert cli.main(["mem", "push", "--user"]) == 1
    assert "memory not pushed" in capsys.readouterr().err

    version = user.store.read("profile.md")["version"]
    result = user.store.append("profile.md", "- still writes [stated]", version)
    assert result["committed"] is True
    assert sync.unpushed(user.directory) == 2


def test_first_run_asks_language_and_remote_once(tmp_path: Path) -> None:
    answers = iter(["it", str(bare(tmp_path / "u.git"))])
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return next(answers)

    assert onboarding.needed()
    assert onboarding.run(ask, interactive=True) is True
    assert userdirs.configured_language() == "it"
    assert userdirs.memory_settings()["remote"].endswith("u.git")
    assert "## Identity" in (userdirs.user_memory_dir() / "profile.md").read_text(encoding="utf-8")
    assert sync.remote_url(userdirs.user_memory_dir()).endswith("u.git")
    assert onboarding.run(ask, interactive=True) is False and len(asked) == 2
    assert onboarding.run(ask, interactive=False) is False


def test_without_a_terminal_nothing_is_asked_or_written() -> None:
    assert onboarding.run(lambda _q: pytest.fail("asked"), interactive=False) is False
    assert not userdirs.config_dir().exists() or userdirs.configured_language() is None


def test_yes_takes_the_defaults_from_config_toml(tmp_path: Path) -> None:
    tomlfile.update(
        userdirs.config_dir(),
        userdirs.config_dir() / "config.toml",
        {"defaults": {"git": {"branch_pattern": "{type}/{ticket}-{slug}", "merge": "squash"}}},
    )
    root = project(tmp_path)
    toml = (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert 'branch_pattern = "{type}/{ticket}-{slug}"' in toml and 'merge = "squash"' in toml
    text = (root / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "Branches: `{type}/{ticket}-{slug}`" in text and "Merge: squash." in text


def test_memory_check_lists_old_style_files_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "old"
    meta = root / ".chassis"
    (meta / "memory" / "topics").mkdir(parents=True)
    (meta / "chassis.toml").write_text('name = "old"\n', encoding="utf-8", newline="\n")
    (meta / "memory" / "profile.md").write_text(
        "- Works on Linux [stated]\n- no tag here\n", encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "preferences.md").write_text(
        "## Roles\n- a [stated] [stated]\n", encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "topics" / "t.md").write_text("- untagged\n", encoding="utf-8", newline="\n")
    before = {p: p.read_bytes() for p in meta.rglob("*") if p.is_file()}
    monkeypatch.chdir(root)

    code = cli.main(["memory", "check", "--scope", "project"])

    out = capsys.readouterr().out
    assert code == 1
    assert "belongs to user memory" in out and "fact without a tag" in out
    assert "more than one tag" in out and "unknown section" in out
    assert "topics/t.md" in out
    assert before == {p: p.read_bytes() for p in meta.rglob("*") if p.is_file()}


def test_memory_check_is_clean_for_fresh_files(capsys: pytest.CaptureFixture[str]) -> None:
    UserMemory.default().ensure()
    assert cli.main(["memory", "check", "--scope", "user"]) == 0
    assert "no problems found" in capsys.readouterr().out


def test_on_stop_pushes_the_user_memory_and_every_project(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from chassis.core.config import AppSettings
    from chassis.projects.repository import ProjectRegistry

    root = project(tmp_path)
    meta = root / ".chassis"
    onboarding.set_remote(str(bare(tmp_path / "user.git")), "on-stop")
    sync.set_remote(meta, str(bare(tmp_path / "project.git")))
    registry = ProjectRegistry(userdirs.projects_file())
    registry.add(root)
    settings = AppSettings()

    server_cmd._push_on_stop(settings, SimpleNamespace(registry=registry))

    assert sync.unpushed(UserMemory.default().directory) == 0 and sync.unpushed(meta) == 0


def test_on_stop_does_nothing_when_push_is_manual(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from chassis.core.config import AppSettings
    from chassis.projects.repository import ProjectRegistry

    project(tmp_path)
    onboarding.set_remote(str(bare(tmp_path / "user.git")), "manual")
    hub = SimpleNamespace(registry=ProjectRegistry(userdirs.projects_file()))
    server_cmd._push_on_stop(AppSettings(), hub)
    assert sync.unpushed(UserMemory.default().directory) == 1
