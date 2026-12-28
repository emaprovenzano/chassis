"""Read-only commands run without a card, only in a Trusted project."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fake_engine import FakeEngine
from test_lifecycle import write_restorable

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.engines.base import PermissionRequest
from chassis.runs.redact import Redactor
from chassis.runs.registry import RunRegistry
from chassis.sessions.approvals import Approvals
from chassis.sessions.manager import SessionManager
from chassis.sessions.read_only import is_read_only

READ_ONLY: list[dict[str, Any]] = [
    {"command": "ls -la"},
    {"command": "git status"},
    {"command": "git log --oneline -5"},
    {"command": "rg foo src"},
    {"CommandLine": "cat README.md"},
    {"command": ["git", "diff"]},
    {"command": "tree -L 2"},
    {"command": "file README.md"},
    {"command": "ls *.py"},
    {"command": "grep x src/*.ts"},
    {"command": "ls | head"},
]

NOT_READ_ONLY: list[dict[str, Any]] = [
    {"command": "cat a > b"},
    {"command": "ls; rm x"},
    {"command": "git push"},
    {"command": "git -C /x status"},
    {"command": "git diff --output=x"},
    {"command": "git branch new"},
    {"command": "git -c core.pager=x log"},
    {"command": "find . -delete"},
    {"command": "find . -exec rm {} \\;"},
    {"command": "rg --pre x foo"},
    {"command": "cat ~/.ssh/id_rsa"},
    {"command": "head /etc/passwd"},
    {"command": "ls ../other"},
    {"command": "rm a"},
    {"command": "python -c 1"},
    {"command": "ls", "cwd": "/elsewhere"},
    {"command": "cat 'unbalanced"},
    # These two options write a file
    {"command": "tree -o out.txt"},
    {"command": "tree -oout.txt"},
    {"command": "file -C -m x"},
    {"command": "file --compile -m x"},
    # A glob from the parent can match ".." and leave the project
    {"command": "cat .*/secret"},
    {"command": "ls .*"},
    {"command": "cat /etc/*"},
]


@pytest.mark.parametrize("tool_input", READ_ONLY)
def test_a_read_only_command_is_recognised(tool_input: dict[str, Any], tmp_path: Path) -> None:
    assert is_read_only(tool_input, tmp_path) is True


@pytest.mark.parametrize("tool_input", NOT_READ_ONLY)
def test_anything_else_asks(tool_input: dict[str, Any], tmp_path: Path) -> None:
    assert is_read_only(tool_input, tmp_path) is False


def _approvals(tmp_path: Path, *, trusted: bool) -> Approvals:
    return Approvals(
        session_id="s",
        redactor=Redactor(),
        append_line=lambda _line: None,
        broadcast=lambda _message: None,
        refresh_status=_noop,
        is_closed=lambda: False,
        cwd=tmp_path,
        trusted=lambda: trusted,
        mode=lambda: "default",
    )


async def _noop() -> None:
    return None


def _asked(approvals: Approvals, tool_input: dict[str, Any]) -> bool:
    request = PermissionRequest(
        tool_name="bash",
        tool_input=tool_input,
        tool_use_id="t1",
        tool_call={"kind": "execute", "rawInput": tool_input},
    )

    async def scenario() -> bool:
        task = asyncio.create_task(approvals.on_permission(request))
        for _ in range(1000):
            if approvals.pending() or task.done():
                break
            await asyncio.sleep(0)
        asked = bool(approvals.pending())
        if asked:
            await approvals.resolve(approvals.pending()[0].approval_id, "deny", None)
        await task
        return asked

    return asyncio.run(scenario())


def test_a_read_only_command_skips_the_card_in_a_trusted_project(tmp_path: Path) -> None:
    assert _asked(_approvals(tmp_path, trusted=True), {"command": "ls -la"}) is False


def test_the_same_command_gets_a_card_in_an_untrusted_project(tmp_path: Path) -> None:
    assert _asked(_approvals(tmp_path, trusted=False), {"command": "ls -la"}) is True


def test_a_write_command_gets_a_card_even_in_a_trusted_project(tmp_path: Path) -> None:
    assert _asked(_approvals(tmp_path, trusted=True), {"command": "rm a"}) is True


def _restored(settings: Settings, catalog: ConnectionCatalog, *, trusted: bool) -> Any:
    """A session a fresh manager restores from disk, with the project's trust."""
    write_restorable(settings, "S-restored")
    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=FakeEngine(),
        entry_of=lambda: SimpleNamespace(trusted=trusted),
    )
    session = manager.maybe_get("S-restored")
    assert session is not None
    return session


def test_a_restored_session_of_a_trusted_project_runs_ls_without_a_card(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    session = _restored(settings, catalog, trusted=True)

    assert _asked(session._approvals, {"command": "ls -la"}) is False


def test_a_restored_session_of_an_untrusted_project_asks(
    settings: Settings, catalog: ConnectionCatalog
) -> None:
    session = _restored(settings, catalog, trusted=False)

    assert _asked(session._approvals, {"command": "ls -la"}) is True


def test_git_dash_c_inside_the_roots_is_read_only(tmp_path: Path) -> None:
    root = tmp_path / "project"
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "meta"
    for folder in (root, worktrees, meta):
        folder.mkdir()
    worktree = worktrees / "S-00001" / "proj-be"
    worktree.mkdir(parents=True)
    roots = (root, worktrees, meta)

    assert is_read_only({"command": f"git -C {worktree} status"}, root, roots) is True
    assert is_read_only({"command": f"git -C {worktree} log --oneline -5"}, root, roots) is True
    assert is_read_only({"command": f"git -C {worktree} diff main...HEAD"}, root, roots) is True
    assert is_read_only({"command": f"git -C {worktree} show HEAD"}, root, roots) is True


def test_git_dash_c_and_shell_operators_outside_the_roots_still_ask(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "meta"
    for folder in (root, worktrees, meta):
        folder.mkdir()
    roots = (root, worktrees, meta)

    assert is_read_only({"command": "git -C /etc status"}, root, roots) is False
    assert is_read_only({"command": "cd x && git status"}, root, roots) is False
    assert is_read_only({"command": "git -c core.pager=x log"}, root, roots) is False


@pytest.fixture()
def worktree_roots(tmp_path: Path) -> tuple[Path, tuple[Path, Path, Path]]:
    root = tmp_path / "project"
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "meta"
    worktree = worktrees / "S-00003-x" / "acme-api"
    for folder in (root, meta, worktree):
        folder.mkdir(parents=True)
    (root / "wt").mkdir()
    return worktree, (root, worktrees, meta)


def test_a_chain_of_read_only_commands_is_recognised(
    worktree_roots: tuple[Path, tuple[Path, Path, Path]],
) -> None:
    worktree, roots = worktree_roots
    commands = [
        f'W={worktree}; git -C "$W" log --oneline -5; echo ---; git -C "$W" status --short',
        f"cd {worktree.as_posix()} && git status && git diff main...HEAD",
        f"git -C {worktree} log --oneline | head -5",
        f"ls -la {worktree}/app 2>/dev/null; cat {worktree}/README.md",
        f'W={worktree}; cat "$W/app/main.py"',
    ]
    for command in commands:
        assert is_read_only({"command": command}, worktree, roots) is True, command


def test_a_chain_with_any_asking_part_asks(
    worktree_roots: tuple[Path, tuple[Path, Path, Path]],
) -> None:
    worktree, roots = worktree_roots
    commands = [
        'W=/etc; cat "$W/passwd"',
        "cd /etc && ls",
        "git status; rm -rf x",
        "ls & rm x",
        "cat x > y",
        "echo $(id)",
        "git log | sh",
        f"cd {worktree} && cd /tmp && ls",
        "X=1 git status",
        "ls ;; ls",
        "; ".join(["ls"] * 21),
        "find . -delete; ls",
    ]
    for command in commands:
        assert is_read_only({"command": command}, worktree, roots) is False, command


def test_a_chain_cannot_change_what_the_shell_or_git_reads(
    worktree_roots: tuple[Path, tuple[Path, Path, Path]],
) -> None:
    worktree, roots = worktree_roots
    commands = [
        "PATH=.; ls",
        f"HOME={worktree}; git log",
        "GIT_DIR=/etc; git status",
        "IFS=/; ls",
        "CDPATH=/etc; cd wt && ls",
        "W='x ../../etc/passwd'; cat $W",
        "path=.; ls",
        "GIT_PAGER=x; git log",
        "W=; ls",
        "W=a*; cat $W",
        "cd wt && ls",
    ]
    for command in commands:
        assert is_read_only({"command": command}, worktree, roots) is False, command


def test_a_chain_cannot_assign_a_variable_already_in_the_environment(
    monkeypatch: pytest.MonkeyPatch,
    worktree_roots: tuple[Path, tuple[Path, Path, Path]],
) -> None:
    worktree, roots = worktree_roots
    monkeypatch.setenv("CHASSIS_T_VAR", "1")

    assert is_read_only({"command": "CHASSIS_T_VAR=x; ls"}, worktree, roots) is False


def test_a_chain_still_allows_the_leads_worktree_chain_and_relative_dot_cd(
    worktree_roots: tuple[Path, tuple[Path, Path, Path]],
) -> None:
    worktree, roots = worktree_roots
    root = roots[0]

    assert (
        is_read_only(
            {
                "command": f'W={worktree}; git -C "$W" log --oneline -5; '
                f'echo ---; git -C "$W" status --short'
            },
            worktree,
            roots,
        )
        is True
    )
    assert is_read_only({"command": "cd ./wt && git status"}, root, roots) is True
    assert (
        is_read_only({"command": f"cd {worktree.as_posix()} && git diff main...HEAD"}, root, roots)
        is True
    )


def test_relative_paths_of_read_only_commands_resolve_from_the_session_cwd(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "meta"
    worktree = worktrees / "S-00001-x" / "acme-api"
    sibling = worktrees / "S-00002-x" / "acme-api"
    for folder in (root, meta, worktree, sibling):
        folder.mkdir(parents=True)
    roots = (root, worktrees, meta)

    assert is_read_only({"command": "cat ../../../../../outside/x"}, worktree, roots) is False
    assert is_read_only({"command": "git -C ../S-00002-x/acme-api status"}, worktree, roots) is True


HOLES = [
    "cat a.txt#; touch PWN",
    "cat notes",
    "head -n 1 notes",
    "cat not*",
    "tree -qo out .",
    "file -bC -mmagic",
    "file --comp -m magic",
    "cat -- -/../../secret",
    "ls missing || W=src; cat $W/etc/hostname",
    "W=src | ls; cat $W/etc/hostname",
    "ls || cd ./sub; cat sublink",
    "cd ./missing; cat sublink",
    "cd ./deep/..; cat sublink",
    "grep -R x .",
    "grep -f notes a.txt",
    "rg -L x",
    "rg -z x",
    "rg -f notes",
    "find -L . -name x",
    "find . -fprintf o x",
    "git diff --outpu=x",
    "git diff -Onotes",
    "git log --output o",
    "tail -f a.txt",
    "wc --files0-from=notes",
    "du --files0-from=notes",
    "tree -R -L 1 -H .",
    "ls -la && cat notes",
]
OK = [
    "ls -la",
    "ls -R src",
    "cat a.txt | head -5",
    "head -n5 a.txt",
    "tail -n +2 a.txt",
    "grep -rn foo src",
    "grep -rn --include=*.py foo .",
    "grep -nA3 foo a.txt",
    "rg -n foo src -g *.py",
    "rg --files | head -20",
    "find . -name *.py -maxdepth 2",
    "find . -mtime -7",
    "git log --oneline -5 --stat",
    "git log -n 3 --format=%h",
    "git diff --stat main...HEAD -- src",
    "git show HEAD:a.txt",
    "git --no-pager diff HEAD~1",
    "git status --porcelain",
    "git branch -a",
    "wc -l a.txt src/x.py",
    "du -sh src",
    "tree -L 2",
    "cat src/*.py",
    "cd ./src && ls -la && cat x.py",
    "stat -c %s a.txt",
    "ls sub/inlink",
]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "secret").write_text("S")
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    (r / "sub").mkdir()
    (r / "-").mkdir()
    (r / "x/y").mkdir(parents=True)
    (r / "a.txt").write_text("foo\n")
    (r / "src/x.py").write_text("foo\n")
    (r / "notes").symlink_to("../secret")
    (r / "sublink").symlink_to("../secret")
    (r / "sub/inlink").symlink_to("../a.txt")
    (r / "deep").symlink_to("x/y")
    return r


@pytest.mark.parametrize("command", HOLES)
def test_the_hostile_commands_ask(command: str, repo: Path) -> None:
    assert is_read_only({"command": command}, repo) is False


@pytest.mark.parametrize("command", OK)
def test_the_allowed_commands_pass(command: str, repo: Path) -> None:
    assert is_read_only({"command": command}, repo) is True


def test_a_workdir_field_outside_the_project_asks(tmp_path: Path) -> None:
    assert is_read_only({"command": "ls", "workdir": str(tmp_path)}, tmp_path) is True
    assert is_read_only({"command": "ls", "workdir": "/etc"}, tmp_path) is False


def test_conflicting_working_folders_ask(tmp_path: Path) -> None:
    assert is_read_only({"command": "ls", "cwd": ".", "workdir": "sub"}, tmp_path) is False
    assert is_read_only({"command": "ls", "cwd": ".", "Cwd": "."}, tmp_path) is True


def test_two_different_commands_are_not_read_only(tmp_path: Path) -> None:
    assert is_read_only({"command": "ls", "CommandLine": "rm x"}, tmp_path) is False
    assert is_read_only({"command": "ls", "CommandLine": "ls"}, tmp_path) is True


def test_git_in_a_bare_repo_folder_inside_the_project_asks(tmp_path: Path) -> None:
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    sub = root / "sub"
    (sub / "objects").mkdir(parents=True)
    (sub / "refs").mkdir()
    (sub / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (sub / "config").write_text("[core]\n\tfsmonitor = touch PWN\n", encoding="utf-8")
    (sub / "wt").mkdir()

    for command in (
        "cd ./sub && git status",
        "git -C sub status",
        "git -C sub diff",
        "cd ./sub/wt && git status",
    ):
        assert is_read_only({"command": command}, root) is False, command

    assert is_read_only({"command": "git status"}, root) is True
    assert is_read_only({"command": "git -C src status"}, root) is True
    worktree = root / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: ../.git/worktrees/wt\n", encoding="utf-8")
    assert is_read_only({"command": "git status"}, worktree) is True
    assert is_read_only({"command": "git -C wt status"}, root) is True


@pytest.mark.parametrize(
    "command",
    [
        "cd ./link && cd .. && cat secret",
        "cd ./link/in && cd ../.. && cat secret",
        "cd ./link && cd ./in && cd .. && cd .. && ls",
    ],
)
def test_a_cd_through_a_link_asks_when_it_goes_back_up(tmp_path: Path, command: str) -> None:
    """The shell goes back by the path it was given, not by the real one."""
    project = tmp_path / "project"
    (project / "a" / "b" / "in").mkdir(parents=True)
    (project / "link").symlink_to("a/b")
    (tmp_path / "secret").write_text("S")
    assert is_read_only({"command": command}, project) is False


@pytest.mark.parametrize(
    "command", ["cat *", "rg foo *", "git diff *", "cd ./sub && sort *", "ls -- *"]
)
def test_a_glob_that_matches_an_option_asks(tmp_path: Path, command: str) -> None:
    (tmp_path / "sub").mkdir()
    for folder in (tmp_path, tmp_path / "sub"):
        (folder / "--output=x").write_text("")
        (folder / "a.txt").write_text("a")
    assert is_read_only({"command": command}, tmp_path) is False


def test_a_glob_of_plain_names_still_passes(tmp_path: Path) -> None:
    (tmp_path / "a-b.txt").write_text("a")
    assert is_read_only({"command": "cat *.txt"}, tmp_path) is True
