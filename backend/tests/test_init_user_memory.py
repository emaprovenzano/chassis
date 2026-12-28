"""init with user memory, generated instructions, git conventions and the language."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from chassis import init, instructions
from chassis.core import tomlfile, userdirs
from chassis.core.projectconf import Check
from chassis.init import agents as init_agents
from chassis.init import deinit_project, init_project, plan_init
from chassis.init import plan as init_plan
from chassis.memory import autosync, backup, repository, schema
from chassis.memory.usermem import UserMemory


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())


def _default_under_home_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        return

    def default(kind: str) -> Path:
        base = Path.home() / "AppData" / "Local" / userdirs.APP_DIR
        return base / "state" if kind == "state" else base

    monkeypatch.setattr(userdirs, "_default", default)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "work" / "shop"
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def git_log(path: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(path), "log", "--format=%s"], capture_output=True, text=True, check=True
    )
    return out.stdout.splitlines()


def test_init_creates_user_memory_once_with_the_fixed_files(repo: Path) -> None:
    plan = init_project(repo)

    user = userdirs.user_memory_dir()
    assert any(s.path == user and s.action == "create" for s in plan.steps)
    assert git_log(user) == ["chassis: init user memory"]
    for name in ("profile.md", "preferences.md"):
        text = (user / name).read_text(encoding="utf-8")
        assert schema.violations("user", name, text) == []
    assert "## Identity" in (user / "profile.md").read_text(encoding="utf-8")

    again = init_project(repo)
    assert again.changes == [] and git_log(user) == ["chassis: init user memory"]


def test_deinit_never_touches_user_memory(repo: Path) -> None:
    init_project(repo)
    before = (userdirs.user_memory_dir() / "profile.md").read_bytes()
    deinit_project(repo)
    assert (userdirs.user_memory_dir() / "profile.md").read_bytes() == before
    assert not (repo / ".chassis" / "instructions.md").exists()


def test_block_imports_rules_user_files_and_project_in_order(repo: Path) -> None:
    init_project(repo)
    claude = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    user = userdirs.user_memory_dir().as_posix()  # XDG is not the default here: forward slashes
    wanted = [
        "@.chassis/instructions.md",
        f"@{user}/profile.md",
        f"@{user}/preferences.md",
        "@.chassis/memory/project.md",
        "@.chassis/memory/MEMORY.md",
    ]
    positions = [claude.index(line) for line in wanted]
    assert positions == sorted(positions)
    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert ".chassis/instructions.md" in agents and "@" not in agents
    listed = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))["instructions"]
    expected = [".chassis/instructions.md", f"{user}/profile.md", f"{user}/preferences.md"]
    assert listed[:3] == expected


def test_agents_block_lists_the_memory_and_does_not_order_a_read_first(repo: Path) -> None:
    """A worker is not told to read the memory before every message."""
    init_project(repo)

    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")

    assert "first" not in agents.lower()
    for name in ("instructions.md", "profile.md", "preferences.md", "project.md", "MEMORY.md"):
        assert name in agents
    assert "The lead reads" in agents and "worker" in agents
    assert "only when" in agents


def test_an_agents_block_of_the_earlier_format_is_brought_up_to_date(repo: Path) -> None:
    init_project(repo)
    plan = plan_init(repo)
    old = init_agents._block_text_v2(plan, False)[0]
    (repo / "AGENTS.md").write_text("# Mine\n\n" + old, encoding="utf-8", newline="\n")

    repaired = init_project(repo)

    notes = {s.path.name: s.note for s in repaired.steps}
    assert notes["AGENTS.md"] == "chassis block updated"
    assert "first" not in (repo / "AGENTS.md").read_text(encoding="utf-8").lower()
    assert init_project(repo).changes == []


def test_an_agents_block_that_says_orchestrator_is_brought_up_to_date(repo: Path) -> None:
    """The role is now called lead; the block chassis wrote before is not a user edit."""
    init_project(repo)
    path = repo / "AGENTS.md"
    current = path.read_text(encoding="utf-8")
    path.write_text(
        current.replace("The lead reads", "The orchestrator reads"), encoding="utf-8", newline="\n"
    )

    repaired = init_project(repo)

    notes = {s.path.name: s.note for s in repaired.steps}
    assert notes["AGENTS.md"] == "chassis block updated"
    assert path.read_text(encoding="utf-8") == current


def test_init_replaces_only_the_managed_block_and_regenerates_the_instructions(
    repo: Path,
) -> None:
    """An old project gets the new block and rules; the rest of the file is kept."""
    init_project(repo)
    plan = plan_init(repo)
    old = init_agents._block_text_v2(plan, False)[0]
    mine_before = "# Mine\n\nKeep this line.\n\n"
    mine_after = "\n## After\n\nAnd this one.\n"
    (repo / "AGENTS.md").write_text(mine_before + old + mine_after, encoding="utf-8", newline="\n")
    (repo / ".chassis" / "instructions.md").write_text(
        "stale rules\n", encoding="utf-8", newline="\n"
    )

    init_project(repo)

    text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert text.startswith(mine_before) and text.endswith(mine_after)
    assert "first" not in text.lower() and "only when its task needs it" in text
    rules = (repo / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "stale rules" not in rules
    assert (
        "A worker reads memory only when its task needs it" in rules
        or "solo se il compito" in rules
    )


def test_default_config_folder_is_written_with_a_tilde(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME")
    _default_under_home_on_windows(monkeypatch)
    plan = plan_init(repo)
    block, _ = init_agents._block_text(plan, True)
    default = userdirs.real_locations()["config dir"].relative_to(Path.home()).as_posix()
    assert f"@~/{default}/memory/profile.md" in block
    assert "\\" not in block.split("@", 1)[1].splitlines()[0]  # never a backslash in an import


def test_repair_brings_the_first_block_format_up_to_date(repo: Path) -> None:
    init_project(repo)
    plan = plan_init(repo)
    old = init_agents._block_text_v1(plan, True, False)
    (repo / "CLAUDE.md").write_text("# Mine\n\n" + old, encoding="utf-8", newline="\n")

    repaired = init_project(repo)

    notes = {s.path.name: s.note for s in repaired.steps}
    assert notes["CLAUDE.md"] == "chassis block updated"
    text = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# Mine") and "@.chassis/instructions.md" in text
    assert text.count("@.chassis/memory/MEMORY.md") == 1
    assert init_project(repo).changes == []


def test_git_conventions_and_checks_are_written_and_rendered(repo: Path) -> None:
    git = {"branch_pattern": "feat/{slug}", "commit_style": "conventional",
           "merge": "no-ff", "push": "on-request"}  # fmt: skip
    plan = init_project(repo, git=git, checks=[Check("be", "uv run pytest -q")])

    toml = (repo / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert 'branch_pattern = "feat/{slug}"' in toml and 'repo = "be"' in toml
    text = (repo / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "Branches: `feat/{slug}`" in text
    assert "Commits: Conventional Commits." in text
    assert "Merge: merge with `--no-ff`." in text
    assert "Push: only when the user asks." in text
    assert "Done = `be`: `uv run pytest -q`." in text
    assert plan.conf.git["merge"] == "no-ff"
    assert text.startswith("<!-- generated by chassis; do not edit -->")
    assert instructions.builtin().splitlines()[0] in text


def test_missing_conventions_render_nothing(repo: Path) -> None:
    init_project(repo)
    text = (repo / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "## Project settings" not in text


def test_existing_meta_gets_only_the_conventions_it_lacks(repo: Path) -> None:
    init_project(repo, git={"merge": "ff"})
    again = init_project(repo, git={"merge": "squash", "push": "never"})
    toml = (repo / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert 'merge = "ff"' in toml and 'push = "never"' in toml and "squash" not in toml
    assert again.changes


def test_the_user_language_never_changes_what_is_stored(repo: Path) -> None:
    tomlfile.update(
        userdirs.config_dir(), userdirs.config_dir() / "config.toml", {"user": {"language": "it"}}
    )
    init_project(repo)
    project = (repo / ".chassis" / "memory" / "project.md").read_text(encoding="utf-8")
    assert "## Purpose" in project and "## Scopo" not in project
    assert "## Identity" in (userdirs.user_memory_dir() / "profile.md").read_text(encoding="utf-8")
    text = (repo / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "Write memory only through" in text and "Scrivi la memoria" not in text
    assert UserMemory.default().exists()


def test_bad_conventions_are_refused(repo: Path) -> None:
    with pytest.raises(init.InitRefused):
        init_project(repo, git={"merge": "rebase"})
    with pytest.raises(init.InitRefused):
        init_project(repo, checks=[Check("/abs", "x")])
    assert not (repo / ".chassis").exists()


def test_init_denies_the_file_tools_on_the_user_memory(repo: Path) -> None:
    plan = init_project(repo)

    settings = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings == {
        "permissions": {"deny": init.claude_deny_rules()},
        "autoMemoryEnabled": False,
    }
    assert any(s.path.name == "settings.json" for s in plan.changes)
    # the XDG folder of the tests is not the default one: absolute form (// = from the fs root)
    target = userdirs.user_memory_dir().as_posix()
    expected = init.claude_absolute(userdirs.user_memory_dir())
    assert init.claude_deny_rules() == [f"Edit({expected}/**)"]  # Write(path) rules never match
    opencode = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))
    assert opencode["permission"] == {"edit": {f"{target}/**": "deny"}}


def test_default_config_folder_uses_the_home_relative_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME")
    _default_under_home_on_windows(monkeypatch)
    default = userdirs.real_locations()["config dir"].relative_to(Path.home()).as_posix()
    assert init.claude_deny_rules() == [f"Edit(~/{default}/memory/**)"]


def test_claude_rules_use_the_posix_form_of_windows_paths() -> None:
    from pathlib import PurePosixPath, PureWindowsPath

    assert init.claude_absolute(PurePosixPath("/home/a/m")) == "//home/a/m"
    assert init.claude_absolute(PureWindowsPath("C:\\Users\\a\\m")) == "//c/Users/a/m"


def test_existing_settings_keep_every_other_key_and_deinit_removes_only_ours(repo: Path) -> None:
    (repo / ".claude").mkdir()
    original = (
        '{\n  "model": "sonnet",\n  "permissions": {\n    "allow": ["Bash(ls)"],\n'
        '    "deny": ["Bash(rm *)"]\n  },\n  "env": {"A": "1"}\n}\n'
    )
    (repo / ".claude" / "settings.json").write_text(original, encoding="utf-8", newline="\n")

    init_project(repo)

    now = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert now["model"] == "sonnet" and now["env"] == {"A": "1"}
    assert now["permissions"]["allow"] == ["Bash(ls)"]
    assert now["permissions"]["deny"][0] == "Bash(rm *)"
    assert set(init.claude_deny_rules()) <= set(now["permissions"]["deny"])
    assert init_project(repo).changes == []

    deinit_project(repo)
    assert (repo / ".claude" / "settings.json").read_text(encoding="utf-8") == original


def test_hand_edited_settings_with_comments_are_listed_not_changed(repo: Path) -> None:
    (repo / ".claude").mkdir()
    text = '{\n  // mine\n  "model": "x"\n}\n'
    (repo / ".claude" / "settings.json").write_text(text, encoding="utf-8", newline="\n")
    plan = init_project(repo)
    assert (repo / ".claude" / "settings.json").read_text(encoding="utf-8") == text
    assert "settings.json" in {s.path.name for s in plan.edited}


def test_opencode_permission_that_is_not_an_object_is_left_alone(repo: Path) -> None:
    (repo / "opencode.json").write_text('{"permission": "allow"}\n', encoding="utf-8", newline="\n")
    init_project(repo)
    assert json.loads((repo / "opencode.json").read_text(encoding="utf-8"))["permission"] == "allow"


def test_a_moved_config_folder_replaces_the_old_rules(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    init_project(repo)
    old = init.claude_deny_rules()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "other"))
    init_project(repo)
    deny = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))[
        "permissions"
    ]["deny"]
    assert not set(old) & set(deny) and set(init.claude_deny_rules()) <= set(deny)


def test_the_blocks_load_the_conventions_and_a_block_without_them_is_upgraded(repo: Path) -> None:
    """``context/conventions.md`` is read at every session start, like project.md."""
    init_project(repo)
    assert "@.chassis/context/conventions.md" in (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`.chassis/context/conventions.md`" in (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert ".chassis/context/conventions.md" in (repo / "opencode.json").read_text(encoding="utf-8")

    plan = plan_init(repo)
    before = init_agents._block_text(plan, True, conventions=False)[0]
    assert "conventions.md" not in before
    (repo / "CLAUDE.md").write_text("# Mine\n\n" + before, encoding="utf-8", newline="\n")

    repaired = init_project(repo)

    notes = {s.path.name: s.note for s in repaired.steps}
    assert notes["CLAUDE.md"] == "chassis block updated"
    assert "@.chassis/context/conventions.md" in (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert init_project(repo).changes == []


class Pushes:
    """Stands in for ``AutoPush``: keeps what was scheduled."""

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


def test_setup_commits_schedule_the_backup_push(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[memory]\nbackup = "git@example.com:me/backup.git"\n', encoding="utf-8")
    pushes = Pushes()
    monkeypatch.setattr(repository, "commit_listener", None)  # put back after the test
    autosync.install(config, pushes)  # type: ignore[arg-type]
    init_project(repo)

    branches = {branch for _, remote, branch in pushes.calls if remote == backup.BACKUP_REMOTE}
    assert backup.USER_BRANCH in branches
    assert len(branches) == 2  # the user memory and the project
    assert all(branch is not None for branch in branches)


def test_setup_commits_push_nothing_without_a_backup(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    pushes = Pushes()
    monkeypatch.setattr(repository, "commit_listener", None)  # put back after the test
    autosync.install(config, pushes)  # type: ignore[arg-type]
    init_project(repo)

    assert pushes.calls == []


def test_the_default_editor_lives_in_tools_and_accounts(tmp_path: Path) -> None:
    """The default editor travels with the user memory, not with config.toml."""
    user = UserMemory(tmp_path / "mem", tmp_path / "state")
    assert user.default_editor() is None  # no memory yet
    user.ensure()
    assert user.default_editor() is None
    user.set_default_editor("code")
    assert user.default_editor() == "code"
    lines = (user.directory / "profile.md").read_text(encoding="utf-8").splitlines()
    assert lines[lines.index("## Tools and accounts") + 1] == "- Editor: code [stated]"
    # Written once: a second save changes nothing (and commits nothing).
    user.set_default_editor("code")
    assert user.default_editor() == "code"
    # Cleared: the line goes, the profile keeps its sections.
    user.set_default_editor("")
    assert user.default_editor() is None
    assert "## Tools and accounts" in (user.directory / "profile.md").read_text(encoding="utf-8")


def test_identity_reads_back_what_a_restored_memory_holds(tmp_path: Path) -> None:
    user = UserMemory(tmp_path / "mem", tmp_path / "state")
    assert user.identity() == {"name": None, "language": None, "theme": None}  # no memory yet
    user.ensure()
    assert user.identity() == {"name": None, "language": None, "theme": None}  # restored without
    user.set_identity({"name": "Ada  Lovelace", "language": "it", "theme": "light"})
    assert user.identity() == {"name": "Ada Lovelace", "language": "it", "theme": "light"}
    lines = (user.directory / "profile.md").read_text(encoding="utf-8").splitlines()
    assert lines[lines.index("## Identity") + 1] == "- Name: Ada Lovelace [stated]"
