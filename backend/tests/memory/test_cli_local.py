"""``chassis mem …`` and ``chassis todo …`` outside a session work on the files."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from chassis import cli
from chassis.memory import schema
from chassis.tools.registry import CLI_KIND_ENV, CLI_TOKEN_ENV, CLI_URL_ENV

PROJECT = schema.template("project", "project.md")
TODO = "---\nname: todo\n---\n## Doing\n\n## Next\n\n## Done\n"


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in (CLI_URL_ENV, CLI_TOKEN_ENV, CLI_KIND_ENV):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "shop"
    meta = root / ".chassis"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "shop"\n\n[project]\nid = "test-cli-0001"\n', encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "project.md").write_text(PROJECT, encoding="utf-8", newline="\n")
    (meta / "memory" / "todo.md").write_text(TODO, encoding="utf-8", newline="\n")
    git(meta, "init", "-q")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return root


def run(root: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = cli.main([*argv, "--root", str(root)])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_list_read_and_search_print_plain_text(root: Path, capsys) -> None:
    code, out, _ = run(root, capsys, "mem", "list")
    assert code == 0 and "project.md" in out
    code, out, _ = run(root, capsys, "mem", "read", "project.md")
    assert code == 0 and out.startswith("path: project.md\nversion: ") and "## Purpose" in out
    code, out, _ = run(root, capsys, "mem", "search", "purpose")
    assert code == 0 and "project.md:" in out


def test_json_prints_the_tool_payload(root: Path, capsys) -> None:
    code, out, _ = run(root, capsys, "mem", "read", "project.md", "--json")
    payload = json.loads(out)
    assert code == 0 and payload["path"] == "project.md" and len(payload["version"]) == 64


def test_a_write_is_committed_as_external_cli(root: Path, capsys) -> None:
    meta = root / ".chassis"
    _, out, _ = run(root, capsys, "mem", "read", "project.md", "--json")
    version = json.loads(out)["version"]
    code, _, _ = run(
        root, capsys, "mem", "append", "project.md", "- Second [stated]", "--version", version
    )
    assert code == 0
    assert "- Second [stated]" in (meta / "memory" / "project.md").read_text(encoding="utf-8")
    assert "Chassis-Source: external/cli" in git(meta, "log", "-1", "--format=%b")


def test_long_text_comes_from_stdin(root: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("---\nname: notes\n---\n- From stdin [stated]\n"))
    code, _, _ = run(root, capsys, "mem", "write", "topics/notes.md")
    assert code == 0
    assert "From stdin" in (root / ".chassis" / "memory" / "topics" / "notes.md").read_text(
        encoding="utf-8"
    )


def test_the_store_rules_apply(root: Path, capsys) -> None:
    code, _, err = run(root, capsys, "mem", "write", "topics/x.md", "- no tag here")
    assert code == 1 and "rejected:no_provenance" in err
    code, _, err = run(
        root, capsys, "mem", "append", "project.md", "- x [stated]", "--version", "bad"
    )
    assert code == 1 and "conflict" in err


def test_a_note_and_the_todo_board(root: Path, capsys) -> None:
    code, out, _ = run(root, capsys, "mem", "note", "remember the milk")
    assert code == 0 and "id:" in out
    assert run(root, capsys, "todo", "add", "T-1", "first thing", "--priority", "1")[0] == 0
    code, out, _ = run(root, capsys, "todo", "list")
    assert code == 0 and "[P1] T-1 first thing" in out
    assert run(root, capsys, "todo", "move", "T-1", "doing")[0] == 0
    assert run(root, capsys, "todo", "prio", "T-1", "3")[0] == 0
    code, out, _ = run(root, capsys, "todo", "list", "--json")
    assert json.loads(out)["doing"][0]["priority"] == 3


def test_a_worker_whose_server_is_gone_still_cannot_write(
    root: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CLI_URL_ENV, "http://127.0.0.1:9/mcp/cli")  # nothing listens there
    monkeypatch.setenv(CLI_TOKEN_ENV, "gone")
    monkeypatch.setenv(CLI_KIND_ENV, "worker")
    assert run(root, capsys, "mem", "list")[0] == 0
    code, _, err = run(root, capsys, "mem", "write", "topics/y.md", "- y [stated]")
    assert code == 1 and "tool_not_available" in err


def test_outside_a_project_the_command_says_so(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "nothing"
    empty.mkdir()
    for name in (CLI_URL_ENV, CLI_TOKEN_ENV, CLI_KIND_ENV):
        monkeypatch.delenv(name, raising=False)
    assert cli.main(["mem", "list", "--root", str(empty)]) == cli.EXIT_USAGE
