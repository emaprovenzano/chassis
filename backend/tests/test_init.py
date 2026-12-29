"""chassis init / deinit on temporary folders only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path

import pytest

from chassis import cli, init
from chassis.commands import launcher
from chassis.core.config import Settings
from chassis.core.discovery import discover_root, resolve_meta, state_dir_for
from chassis.core.safefs import UnsafePath
from chassis.init import InitRefused, deinit_project, init_project, plan_init
from chassis.init import apply as init_apply
from chassis.init import plan as init_plan
from chassis.memory.repository import MemoryStore
from chassis.memory.todo import TodoBoard


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A fake home (so $HOME checks have a known place) and no system-folder refusals."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Path.home() on Windows
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    return home


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/objects" not in p.as_posix() and "/.git/" not in p.as_posix()
    }


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path / "work" / "shop")


def test_fresh_single_repo(repo: Path) -> None:
    plan = init_project(repo)

    assert plan.root == repo and plan.meta == repo / ".chassis"
    assert not (repo / ".chassis" / "root.toml").exists()
    exclude = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert "# chassis:begin\n.chassis/\n# chassis:end" in exclude
    ignore = (repo / ".chassis" / ".gitignore").read_text(encoding="utf-8")
    assert ignore == "history/\ninstructions.md\n"
    assert not git(repo / ".chassis", "ls-files").count("instructions.md")
    untracked = git(repo, "status", "--porcelain")
    assert ".chassis" not in untracked and "CLAUDE.md" in untracked
    assert git(repo / ".chassis", "log", "--format=%s").strip() == "chassis: init memory"
    conf = tomllib.loads((repo / ".chassis" / "chassis.toml").read_text(encoding="utf-8"))
    assert conf["name"] == "shop" and conf["project"]["id"] == plan.pid
    assert "meta" not in conf
    assert uuid.UUID(plan.pid).version == 4
    mcp = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp == {"mcpServers": {"chassis-mem": init.MCP_JSON_SERVER}}
    opencode = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))
    assert opencode["mcp"]["chassis-mem"] == init.OPENCODE_SERVER
    assert opencode["mcp"]["chassis-mem"]["environment"] == {"CHASSIS_HARNESS": "opencode"}
    assert mcp["mcpServers"]["chassis-mem"]["env"] == {"CHASSIS_HARNESS": "claude-code"}
    assert opencode["instructions"][0] == ".chassis/instructions.md"
    assert opencode["instructions"][-1] == ".chassis/memory/MEMORY.md"
    claude = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert "@.chassis/memory/MEMORY.md" in claude and "mem_append" in claude
    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert "@" not in agents and ".chassis/memory/MEMORY.md" in agents


def test_init_turns_claude_auto_memory_off_and_deinit_restores(repo: Path) -> None:
    settings = repo / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"model": "opus"}\n', encoding="utf-8")

    init_project(repo)
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["autoMemoryEnabled"] is False and data["model"] == "opus"
    assert init_project(repo).changes == []

    deinit_project(repo)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"model": "opus"}


def test_init_upgrades_the_old_default_server_entries(repo: Path) -> None:
    (repo / ".mcp.json").write_text(
        '{"mcpServers": {"chassis-mem": {"type": "stdio", "command": "chassis", '
        '"args": ["mem-mcp"]}}}\n',
        encoding="utf-8",
    )
    init_project(repo)
    mcp = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp["mcpServers"]["chassis-mem"] == init.MCP_JSON_SERVER


def test_new_meta_passes_the_memory_validator_and_tools(repo: Path) -> None:
    init_project(repo)
    meta = repo / ".chassis"
    store = MemoryStore(meta)

    paths = {item["path"] for item in store.list()}
    assert {"MEMORY.md", "todo.md"} <= paths
    board = TodoBoard(store, repo)
    assert board.list()["doing"] == []
    board.add("first", "Try chassis")
    version = store.read("MEMORY.md")["version"]
    store.append("MEMORY.md", "- chassis is set up [stated]", version)
    assert [t["id"] for t in board.list()["next"]] == ["first"]
    root = discover_root(None, {}, repo / "src" if (repo / "src").exists() else repo)
    assert resolve_meta(root) == meta.resolve()
    assert Settings(root=repo).meta_dir == meta.resolve()


def test_deleting_state_dir_does_not_lose_the_project(repo: Path) -> None:
    init_project(repo)
    import shutil

    state = state_dir_for(repo)
    state.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(state)
    (repo / "src").mkdir()
    assert discover_root(None, {}, repo / "src") == repo


def test_an_existing_project_table_gets_the_id_inside_it(tmp_path: Path) -> None:
    """A second ``[project]`` header made the file invalid TOML.

    The project badge colour is written into the same ``chassis.toml``; with two ``[project]``
    tables every later write (and read) of the file failed, so Settings answered 500.
    """
    root = tmp_path / "shop"
    root.mkdir()
    make_repo(root)
    conf = root / ".chassis" / "chassis.toml"
    conf.parent.mkdir()
    conf.write_text(
        '[project]\nname = "shop"\n\n[git]\nbranch = "main"\n', encoding="utf-8", newline="\n"
    )

    plan = init_project(root)

    data = tomllib.loads(conf.read_text(encoding="utf-8"))
    assert data["project"]["name"] == "shop"
    assert data["project"]["id"] == plan.pid
    assert data["git"]["branch"] == "main"
    assert conf.read_text(encoding="utf-8").count("[project]") == 1


FOREIGN = {
    "CLAUDE.md": "# Mine\n\nRules I wrote.\n",
    "AGENTS.md": "No trailing newline",
    ".mcp.json": (
        '{\n    "mcpServers": {\n        "other": {"command": "x",\n   "args": [1,  2]}\n'
        '    },\n    "keep":   true\n}\n'
    ),
    "opencode.json": (
        '{\n  "$schema": "https://opencode.ai/config.json",\n  "model": "a/b",\n'
        '  "instructions": ["CONTRIBUTING.md"]\n}\n'
    ),
}


def test_existing_files_keep_foreign_content_byte_for_byte(repo: Path) -> None:
    for name, text in FOREIGN.items():
        (repo / name).write_text(text, encoding="utf-8", newline="\n")

    plan = init_project(repo)

    touched = {s.path.name for s in plan.changes}
    assert {"CLAUDE.md", "AGENTS.md", ".mcp.json", "opencode.json"} <= touched
    for name, text in FOREIGN.items():
        now = (repo / name).read_text(encoding="utf-8")
        if name.endswith(".json"):
            assert now.startswith(text[: text.index('"other"') if "other" in text else 40])
            assert json.loads(now)["mcpServers" if name == ".mcp.json" else "mcp"]
        else:
            assert now.startswith(text)
    assert json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["other"][
        "args"
    ] == [1, 2]
    listed = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))["instructions"]
    assert listed[0] == "CONTRIBUTING.md" and listed[-1] == ".chassis/memory/MEMORY.md"

    deinit_project(repo)

    for name, text in FOREIGN.items():
        assert (repo / name).read_text(encoding="utf-8").rstrip("\n") == text.rstrip("\n"), name


def test_init_twice_changes_nothing_and_deinit_then_init_is_identical(repo: Path) -> None:
    for name, text in FOREIGN.items():
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    init_project(repo)
    first = snapshot(repo)

    again = init_project(repo)
    assert again.changes == [] and snapshot(repo) == first

    deinit_project(repo)
    assert (repo / ".chassis" / "memory" / "MEMORY.md").exists()
    assert not (repo / ".chassis" / "root.toml").exists()
    init_project(repo)
    assert snapshot(repo) == first


def test_deinit_removes_files_init_created_and_keeps_meta(repo: Path) -> None:
    init_project(repo)
    meta_before = snapshot(repo / ".chassis")
    meta_before.pop("instructions.md")  # generated: deinit removes it

    plan = deinit_project(repo)

    assert plan.meta == repo / ".chassis"
    for name in ("CLAUDE.md", "AGENTS.md", ".mcp.json", "opencode.json"):
        assert not (repo / name).exists(), name
    assert "chassis" not in (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert snapshot(repo / ".chassis") == meta_before


def test_dry_run_changes_nothing(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("mine\n", encoding="utf-8", newline="\n")
    before = snapshot(repo)

    plan = init_project(repo, dry_run=True)

    assert plan.changes
    assert snapshot(repo) == before
    assert not (repo / ".chassis").exists()
    lines = plan.render()
    assert any("CLAUDE.md" in line and "add" in line for line in lines)


def test_repair_recreates_missing_and_lists_hand_edits(repo: Path) -> None:
    init_project(repo)
    (repo / ".chassis" / ".gitignore").unlink()
    (repo / "AGENTS.md").unlink()
    mcp = {"mcpServers": {"chassis-mem": {"command": "mine", "args": []}}}
    (repo / ".mcp.json").write_text(json.dumps(mcp), encoding="utf-8", newline="\n")
    claude = (
        (repo / "CLAUDE.md").read_text(encoding="utf-8").replace("never edit", "please do not edit")
    )
    (repo / "CLAUDE.md").write_text(claude, encoding="utf-8", newline="\n")

    (repo / "sub").mkdir()
    plan = init_project(repo / "sub")

    assert plan.repair
    assert (repo / ".chassis" / ".gitignore").exists() and (repo / "AGENTS.md").exists()
    edited = {s.path.name for s in plan.edited}
    assert edited == {".mcp.json", "CLAUDE.md"}
    assert json.loads((repo / ".mcp.json").read_text(encoding="utf-8")) == mcp
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == claude


def test_comments_in_opencode_json_leave_the_file_alone(repo: Path) -> None:
    text = '{\n  // my config\n  "model": "a/b"\n}\n'
    (repo / "opencode.json").write_text(text, encoding="utf-8", newline="\n")

    plan = init_project(repo)

    assert (repo / "opencode.json").read_text(encoding="utf-8") == text
    assert "opencode.json" in {s.path.name for s in plan.edited}


@pytest.mark.parametrize("where", ["root", "home", "parent_of_home"])
def test_refuses_root_home_and_its_parents(where: str, sandbox: Path) -> None:
    target = {"root": Path("/"), "home": sandbox, "parent_of_home": sandbox.parent}[where]
    if where != "root":
        make_repo(target)
    with pytest.raises(InitRefused):
        init_project(target)
    assert not (target / ".chassis").exists()


def test_a_test_run_refuses_a_project_outside_its_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The guard covers the project a command names, not only the user dirs."""
    monkeypatch.setenv("CHASSIS_TEST_ROOT", str(tmp_path / "isolated"))
    monkeypatch.setattr(init_apply, "TEST_TEMP_DIRS", ())
    real = make_repo(tmp_path / "real-project")
    with pytest.raises(InitRefused, match="outside the test root"):
        init_project(real)
    assert not (real / ".chassis").exists()


def test_a_test_run_initialises_a_project_inside_its_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    isolated = tmp_path / "isolated"
    monkeypatch.setenv("CHASSIS_TEST_ROOT", str(isolated))
    project = make_repo(isolated / "shop")
    plan = init_project(project)
    assert plan.root == project and (project / ".chassis").is_dir()


def test_a_test_run_may_use_the_folder_the_harness_allows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """conftest points TEST_TEMP_DIRS at pytest's base temp: a project there is allowed."""
    monkeypatch.setenv("CHASSIS_TEST_ROOT", str(tmp_path / "isolated"))
    monkeypatch.setattr(init_apply, "TEST_TEMP_DIRS", (str(tmp_path),))
    project = make_repo(tmp_path / "work" / "shop")
    init_project(project)
    assert (project / ".chassis").is_dir()


def test_refuses_system_folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", (str(tmp_path / "sys"),))
    repo = make_repo(tmp_path / "sys" / "deep" / "proj")
    with pytest.raises(InitRefused, match="system folder"):
        init_project(repo)


def test_default_system_folders_cover_tmp_and_etc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", init.DEFAULT_SYSTEM_DIRS)
    assert init.refusal(Path("/tmp/project"))
    assert init.refusal(Path("/etc"))
    assert init.refusal(Path("/var/lib/x"))


def test_code_folder_with_many_repos_needs_the_explicit_flag(tmp_path: Path) -> None:
    code = tmp_path / "code"
    for n in range(init.BROAD_LIMIT + 1):
        make_repo(code / f"r{n}")

    plan = plan_init(code)
    assert plan.broad and any("code folder" in str(w) for w in plan.warnings)
    with pytest.raises(InitRefused, match="--yes"):
        init_project(code)
    assert not (code / ".chassis").exists()

    init_project(code, allow_broad=True)
    assert (code / ".chassis" / "chassis.toml").exists()


def test_non_git_folder_without_repos_is_refused(tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    with pytest.raises(InitRefused, match="not a git repo"):
        init_project(tmp_path / "plain")


def test_new_folder_becomes_a_project_only_when_asked(tmp_path: Path) -> None:
    folder = tmp_path / "fresh"
    folder.mkdir()
    with pytest.raises(init.NotARepo):
        plan_init(folder)

    plan = plan_init(folder, new_repo=True)  # the plan touches nothing
    assert [s.note for s in plan.steps if s.path == folder / ".git"] == ["git init"]
    assert not (folder / ".git").exists()

    init_project(folder, new_repo=True)
    assert (folder / ".git").is_dir()
    assert (folder / ".chassis" / "chassis.toml").exists()


def test_new_repo_starts_on_main_whatever_git_is_set_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "init.defaultBranch")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "master")
    folder = tmp_path / "fresh"
    folder.mkdir()

    init_project(folder, new_repo=True)

    assert git(folder, "symbolic-ref", "--short", "HEAD").strip() == "main"


def test_new_repo_changes_nothing_for_a_git_repo_or_a_refused_folder(
    repo: Path, tmp_path: Path
) -> None:
    assert not [s for s in plan_init(repo, new_repo=True).steps if s.path == repo / ".git"]
    with pytest.raises(InitRefused, match="not a folder"):
        plan_init(tmp_path / "missing", new_repo=True)
    with pytest.raises(InitRefused, match="filesystem root"):
        plan_init(Path(Path.cwd().anchor), new_repo=True)


def test_cli_init_asks_before_initialising_git_in_a_new_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "fresh"
    folder.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["init", "--yes"]) == 2  # never automatic
    assert not (folder / ".git").exists()

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr(init.onboarding, "run", lambda **_kwargs: None)
    monkeypatch.setattr(init.conventions, "ask_git", lambda ask, given: {})
    monkeypatch.setattr(init.conventions, "ask_checks", lambda ask, given: [])
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert cli.main(["init"]) == 2
    assert not (folder / ".git").exists()

    answers = iter(["y", "n", "y"])  # git here, keep it restricted, apply the plan
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert cli.main(["init"]) == 0
    assert (folder / ".git").is_dir() and (folder / ".chassis" / "chassis.toml").exists()


def test_a_repo_next_to_other_repos_is_the_project_and_its_parent_is_a_multi_repo_project(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "ws"
    api = make_repo(ws / "api")
    make_repo(ws / "web")

    one = init_project(api)  # the folder picked is the project: nothing is asked
    assert one.root == api
    assert (api / ".chassis" / "chassis.toml").exists() and not (ws / ".chassis").exists()

    many = init_project(ws)  # the parent folder is a project of several repos
    assert many.root == ws
    assert (ws / ".chassis" / "chassis.toml").exists()


def test_subfolder_of_a_repo_uses_the_repo_root(repo: Path) -> None:
    (repo / "src").mkdir()
    plan = init_project(repo / "src")
    assert plan.root == repo and any("inside the git repo" in str(w) for w in plan.warnings)


def test_cli_init_and_deinit(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)

    assert cli.main(["init"]) == 1  # no tty, no --yes
    assert not (repo / ".chassis").exists()
    assert "pass --yes" in capsys.readouterr().err

    assert cli.main(["init", "--dry-run"]) == 0
    assert not (repo / ".chassis").exists()

    assert cli.main(["init", "--yes"]) == 0
    assert (repo / ".chassis" / "chassis.toml").exists()
    assert f"ok      project  registered shop ({repo.resolve()})" in capsys.readouterr().out
    assert [e.path for e in launcher.registry().list()] == [repo.resolve()]
    assert cli.main(["init", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "nothing to do" in out and f"already registered shop ({repo.resolve()})" in out
    assert len(launcher.registry().list()) == 1

    assert cli.main(["deinit", "--yes"]) == 0
    assert ".chassis folder kept at" in capsys.readouterr().out
    assert (repo / ".chassis").is_dir()


def test_cli_init_accepts_root_instead_of_the_positional_path(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:  # fmt: skip
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the flag names the project, not the current directory

    assert cli.main(["init", "--root", str(repo), "--yes"]) == 0

    assert (repo / ".chassis" / "chassis.toml").is_file()
    assert not (elsewhere / ".chassis").exists()
    assert "init" in capsys.readouterr().out


def test_cli_refuses_a_code_folder_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = tmp_path / "code"
    for n in range(init.BROAD_LIMIT + 1):
        make_repo(code / f"r{n}")

    assert cli.main(["init", str(code)]) == 1
    assert "code folder" in capsys.readouterr().out
    assert cli.main(["init", str(code), "--yes"]) == 0


def test_block_does_not_import_what_the_file_already_imports(repo: Path) -> None:
    original = "# Mine\n@.chassis/memory/MEMORY.md\n"
    (repo / "CLAUDE.md").write_text(original, encoding="utf-8", newline="\n")
    (repo / "AGENTS.md").write_text(
        "Start from .chassis/memory/MEMORY.md\n", encoding="utf-8", newline="\n"
    )

    plan = init_project(repo)

    claude = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude.count("@.chassis/memory/MEMORY.md") == 1
    assert "mem_append" in claude
    assert (repo / "AGENTS.md").read_text(encoding="utf-8").count(".chassis/memory/MEMORY.md") == 1
    notes = {s.path.name: s.note for s in plan.changes}
    assert "import already present" in notes["CLAUDE.md"]
    assert "import already present" in notes["AGENTS.md"]

    first = snapshot(repo)
    assert init_project(repo).changes == [] and snapshot(repo) == first

    deinit_project(repo)
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == original


def test_the_generated_blocks_carry_the_tools_or_cli_rule_and_old_blocks_are_upgraded(
    repo: Path,
) -> None:
    from chassis.memory.startblock import TOOLS_RULE

    init_project(repo)
    for name in ("CLAUDE.md", "AGENTS.md"):
        assert TOOLS_RULE in (repo / name).read_text(encoding="utf-8")

    for name in ("CLAUDE.md", "AGENTS.md"):  # a block written before S-00073 has no rule
        path = repo / name
        path.write_text(
            path.read_text(encoding="utf-8").replace(TOOLS_RULE + "\n", ""),
            encoding="utf-8",
            newline="\n",
        )
    init_project(repo)
    for name in ("CLAUDE.md", "AGENTS.md"):
        assert TOOLS_RULE in (repo / name).read_text(encoding="utf-8")


def test_context_files_added_to_an_existing_meta_are_not_an_external_edit(repo: Path) -> None:
    init_project(repo)
    meta = resolve_meta(repo)
    (meta / "context" / "architecture.md").unlink()
    git(meta, "add", "-A")
    git(meta, "commit", "-q", "-m", "drop a context file")

    init_project(repo)

    assert (meta / "context" / "architecture.md").exists()
    assert git(meta, "status", "--porcelain", "--", "memory", "context") == ""
    last = git(meta, "log", "-1", "--format=%B")
    assert "external edit" not in last and "Chassis-Source: init" in last
    assert MemoryStore(meta).capture_external().committed == []


def test_non_tty_init_without_yes_ends_with_the_not_applied_line(repo: Path) -> None:
    # One pipe for both streams, as a script or CI log sees them: the line is the last one.
    run = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from chassis import cli; from chassis.init import apply, plan; "
            "plan.SYSTEM_DIRS = (); apply.TEST_TEMP_DIRS = (sys.argv[2],); "
            "sys.exit(cli.main(['init', sys.argv[1]]))",
            str(repo),
            str(repo.parent.parent),  # tmp_path: the folder the harness allows
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "HOME": str(repo.parent), "NO_COLOR": "1"},
        check=False,
    )
    lines = run.stdout.strip().splitlines()
    assert run.returncode == 1
    assert "not applied" in lines[-1] and "--yes" in lines[-1]
    assert len(lines) > 3 and sum("not applied" in ln for ln in lines) == 1


def test_repair_of_a_meta_with_only_the_config_writes_the_whole_skeleton(repo: Path) -> None:
    root = repo
    meta = root / ".chassis"
    meta.mkdir()
    (meta / "chassis.toml").write_text('name = "old"\n', encoding="utf-8", newline="\n")
    init_project(root)
    assert (meta / "memory" / "MEMORY.md").is_file()
    assert (meta / "memory" / "todo.md").is_file()
    assert len(list((meta / "context").iterdir())) == 6


def test_init_commits_an_untracked_chassis_toml_and_leaves_other_staged_files(repo: Path) -> None:
    init_project(repo)
    meta = repo / ".chassis"
    git(meta, "rm", "--cached", "-q", "chassis.toml")
    git(meta, "commit", "-q", "-m", "drop the settings")
    assert "chassis.toml" in git(meta, "status", "--porcelain")
    (meta / "memory" / "other.md").write_text("- other\n", encoding="utf-8")
    git(meta, "add", "memory/other.md")

    init_project(repo)

    assert git(meta, "log", "-1", "--format=%s").strip() == "chassis: project settings"
    assert "chassis.toml" in git(meta, "ls-files").splitlines()
    assert git(meta, "status", "--porcelain").splitlines() == ["A  memory/other.md"]
    head = git(meta, "rev-parse", "HEAD").strip()

    init_project(repo)

    assert git(meta, "rev-parse", "HEAD").strip() == head
    assert git(meta, "status", "--porcelain").splitlines() == ["A  memory/other.md"]


def test_plan_says_whether_there_is_something_to_gather(tmp_path: Path) -> None:
    from chassis.projects.service import plan_json

    empty = tmp_path / "empty"
    empty.mkdir()
    assert plan_json(plan_init(empty, new_repo=True))["has_material"] is False
    (empty / "notes.md").write_text("x\n", encoding="utf-8")
    assert plan_json(plan_init(empty, new_repo=True))["has_material"] is True


def test_the_plan_lists_every_file_it_creates(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    root.mkdir()
    plan = plan_init(root, new_repo=True)
    listed = {
        s.path.relative_to(root).as_posix()
        for s in plan.steps
        if s.action == "create" and s.path.is_relative_to(root)
    }
    for name in ("chassis.toml", "memory/MEMORY.md", "memory/project.md", "memory/todo.md"):
        assert f".chassis/{name}" in listed
    assert len([p for p in listed if p.startswith(".chassis/context/")]) == 6
    done = init_project(root, new_repo=True)
    written = {
        p.relative_to(root).as_posix() for p in (root / ".chassis").rglob("*") if p.is_file()
    }
    assert {p for p in listed if p.startswith(".chassis/")} <= written
    assert plan.root == done.root


def test_init_through_a_linked_meta_creates_nothing_outside(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plan refuses the link; even a plan that skips it writes nothing (second fence)."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (repo / ".chassis").symlink_to(outside)
    monkeypatch.setattr(
        init_apply,
        "_layout",
        lambda path, new_repo=False: (repo, repo / ".chassis", False, False, []),
    )

    with pytest.raises(UnsafePath):
        init_project(repo)

    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("name", ["memory", "context"])
def test_init_with_a_linked_memory_or_context_is_refused(name: str, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".chassis").mkdir()
    (root / ".chassis" / name).symlink_to(outside)

    with pytest.raises(InitRefused) as caught:
        plan_init(root, new_repo=True)

    assert caught.value.code == "META_LINK"
    assert list(outside.iterdir()) == []
