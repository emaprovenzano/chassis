"""CLI argument parsing and startup behaviour."""

from __future__ import annotations

import argparse
import logging
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from chassis import cli
from chassis.commands import common, launcher, purge
from chassis.commands import server as server_cmd
from chassis.core import userdirs
from chassis.core.auth import SessionStore, ensure_token_hash
from chassis.projects.repository import ProjectRegistry


def test_no_subcommand_starts_the_project() -> None:
    args = cli.parse_args([])
    assert args.command == "start"
    assert args.root is None and args.port is None and args.browser is False


def test_options_without_subcommand_start(tmp_path: Path) -> None:
    args = cli.parse_args(["--root", str(tmp_path), "--port", "8770", "--browser", "--no-browser"])
    assert args.command == "start"
    assert (args.root, args.port, args.browser, args.no_browser) == (tmp_path, 8770, True, True)


def test_app_is_an_accepted_no_op_and_browser_is_the_way_out_of_the_window() -> None:
    """The old desktop launcher runs ``chassis open --app``: it must still parse."""
    for argv in (["open", "--app"], ["start", "--app"], ["--app"]):
        assert cli.parse_args(argv).browser is False
    assert cli.parse_args(["open", "--browser"]).browser is True
    assert cli.parse_args(["start", "--browser"]).browser is True


def test_worktrees_remove_takes_root_before_or_after_remove(tmp_path: Path) -> None:
    root = tmp_path / "project"
    before = cli.parse_args(["worktrees", "--root", str(root), "remove", "S-00001"])
    after = cli.parse_args(["worktrees", "remove", "S-00001", "--root", str(root)])
    absent = cli.parse_args(["worktrees", "remove", "S-00001"])
    assert before.root == root and before.action == "remove"
    assert after.root == root and after.action == "remove"
    assert absent.root is None and absent.action == "remove"


def test_python_m_chassis_status_works_without_stdout_and_stderr(tmp_path: Path) -> None:
    code = (
        "import sys; sys.stdout = None; sys.stderr = None; "
        "import runpy; sys.argv = ['chassis', 'status']; "
        "runpy.run_module('chassis', run_name='__main__')"
    )
    done = subprocess.run(
        [sys.executable, "-P", "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == cli.EXIT_NOT_RUNNING


def test_serve_options_parsed() -> None:
    args = cli.parse_args(["serve", "--port", "0", "--log", "quiet"])
    assert (args.command, args.port, args.log) == ("serve", 0, "quiet")


def test_serve_prints_no_token_and_registers_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # serve leaves the folder it was started from; put it back after
    served: dict[str, tuple[str, int]] = {}
    monkeypatch.setattr(
        server_cmd, "_serve", lambda app, socks, level: served.update(addr=socks[0].getsockname())
    )

    assert cli.main(["serve", "--port", "0"]) == 0

    out = capsys.readouterr().out
    assert re.fullmatch(r"running serve  http://chassis\.localhost:\d+/\n", out)
    assert "token" not in out and "code" not in out
    assert served["addr"][0] == "127.0.0.1"
    # a token hash exists for the server, in the user state dir
    assert (userdirs.state_dir() / "token.sha256").is_file()
    assert not (userdirs.state_dir() / "server.json").exists()  # removed at exit


def test_serve_reports_a_port_in_use(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # serve leaves the folder it was started from; put it back after
    holder = socket.socket()
    holder.bind((common.HOST, 0))
    holder.listen()
    try:
        assert cli.main(["serve", "--port", str(holder.getsockname()[1])]) == 1
    finally:
        holder.close()
    assert "cannot listen" in capsys.readouterr().err


def test_token_reset_ends_logins(capsys: pytest.CaptureFixture[str]) -> None:
    sessions = SessionStore(userdirs.state_dir())
    secret = sessions.create()
    first = ensure_token_hash(userdirs.state_dir())

    assert cli.main(["token", "--reset"]) == 0

    assert "login ended" in capsys.readouterr().out
    assert not sessions.valid(secret)
    assert ensure_token_hash(userdirs.state_dir()) != first


def _access(method: str, status: int) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", method, "/api/runs", "1.1", status),
        None,
    )


def test_quiet_access_filter_hides_only_successful_gets() -> None:
    quiet = server_cmd.QuietAccessFilter()
    assert quiet.filter(_access("GET", 200)) is False
    assert quiet.filter(_access("GET", 304)) is False
    assert quiet.filter(_access("GET", 401)) is True
    assert quiet.filter(_access("GET", 500)) is True
    assert quiet.filter(_access("POST", 200)) is True


def test_access_log_hides_login_codes_and_tokens() -> None:
    quiet = server_cmd.QuietAccessFilter()
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/?code=abc123&x=1", "1.1", 401), None,
    )  # fmt: skip
    assert quiet.filter(record) is True
    assert "abc123" not in record.getMessage() and "code=<hidden>&x=1" in record.getMessage()
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "POST", "/api/x?token=secret", "1.1", 500), None,
    )  # fmt: skip
    quiet.filter(record)
    assert "secret" not in record.getMessage()


def test_log_level_option() -> None:
    # unset falls back to server.log_level in config.toml (or info), resolved in the server
    assert cli.parse_args(["serve"]).log is None
    assert cli.parse_args(["serve", "--log", "info"]).log == "info"
    assert cli.parse_args(["serve", "-l", "verbose"]).log == "verbose"
    assert cli.parse_args(["start", "-v"]).log == "verbose"
    assert cli.parse_args(["start"]).log is None
    with pytest.raises(SystemExit):
        cli.parse_args(["start", "--log", "ai_supp"])  # the internal names are not flags


def _project(base: Path) -> Path:
    root = base / "work"
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text(
        'name = "x"\n\n[project]\nid = "test-cli-proj01"\n', encoding="utf-8", newline="\n"
    )
    (root / "x-be" / "src").mkdir(parents=True)
    return root


def test_other_commands_discover_the_project_too(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    root = _project(tmp_path)
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.chdir(root / "x-be")

    assert cli.main(["sessions", "close", "--stale"]) == 0
    assert "nothing stale" in capsys.readouterr().out


def test_mem_mcp_without_arguments_uses_discovery_and_root_staging(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = _project(tmp_path)
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.chdir(root / "x-be" / "src")
    calls: list[tuple[Path, Path | None, Path | None]] = []
    monkeypatch.setattr(
        "chassis.memory.mcp.run_stdio",
        lambda meta, staging, root_, *_rest: calls.append((meta, staging, root_)),
    )

    assert cli.main(["mem", "mcp"]) == 0

    from chassis.core.discovery import state_dir_for

    staging = state_dir_for(root, root / ".chassis") / "staging.sqlite"
    assert calls == [(root / ".chassis", staging, root)]


def test_mem_mcp_overrides_keep_working(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, Path | None, Path | None]] = []
    monkeypatch.setattr(
        "chassis.memory.mcp.run_stdio",
        lambda meta, staging, root_, *_rest: calls.append((meta, staging, root_)),
    )
    meta, staging = tmp_path / "m", tmp_path / "s.sqlite"

    assert cli.main(["mem", "mcp", "--meta-dir", str(meta), "--staging", str(staging)]) == 0

    assert calls == [(meta, staging, None)]


# -- commands, aliases and exit codes ---------------------------------------


def test_confirm_with_no_answer_is_no(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def eof(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)

    assert common.confirm("x") is False


def test_purge_confirmation_with_no_answer_is_not_applied(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(purge.sys.stdin, "isatty", lambda: True)

    def eof(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)

    assert purge._confirmed(argparse.Namespace(yes=False, force=False), purge.Plan()) is False  # noqa: SLF001
    assert "not applied" in capsys.readouterr().err


def test_init_with_no_answer_is_not_applied(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from chassis.init import apply as init_apply
    from chassis.init import onboarding
    from chassis.init import plan as init_plan

    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    monkeypatch.setattr(init_apply, "TEST_TEMP_DIRS", (str(tmp_path),))
    monkeypatch.setenv("HOME", str(root.parent))
    monkeypatch.setenv("USERPROFILE", str(root.parent))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def eof(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert onboarding.needed()

    assert cli.main(["init", str(root)]) == cli.EXIT_ERROR
    assert "not applied" in capsys.readouterr().err.splitlines()[-1]


def test_help_lists_the_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--help"])
    assert stopped.value.code == 0
    out = capsys.readouterr().out
    for command in ("start", "stop", "restart", "status", "open", "sessions", "mem", "init"):
        assert command in out
    # the hidden aliases are not offered as commands
    assert "\n    launch" not in out


def test_an_unknown_command_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["nope"])
    assert stopped.value.code == cli.EXIT_USAGE
    assert "unknown command" in capsys.readouterr().err


def test_hidden_aliases_translate_to_the_new_commands() -> None:
    assert cli.parse_args(["launch"]).command == "start"
    check = cli.parse_args(["memory", "check"])
    assert (check.command, check.action) == ("mem", "check")


def test_sessions_close_applies_unless_dry_run() -> None:
    assert cli.parse_args(["sessions", "close", "--stale"]).apply is True
    assert cli.parse_args(["sessions", "close", "--stale", "--dry-run"]).apply is False


def test_mem_without_an_action_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["mem"]) == cli.EXIT_USAGE
    assert "push" in capsys.readouterr().out


def test_restart_stops_before_starting(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(launcher, "stop", lambda **_: (calls.append("stop"), cli.EXIT_OK)[1])
    monkeypatch.setattr(server_cmd, "start", lambda _args: (calls.append("start"), cli.EXIT_OK)[1])

    assert cli.main(["restart", "--no-browser"]) == cli.EXIT_OK

    assert calls == ["stop", "start"]


def test_status_without_a_server_says_so_and_exits_3(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["status"]) == cli.EXIT_NOT_RUNNING
    out = capsys.readouterr().out
    assert "not running" in out and "chassis start" in out


def test_status_json_is_machine_readable(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    import json

    root = _project(tmp_path)
    ProjectRegistry(userdirs.projects_file()).add(root)
    assert cli.main(["status", "--json"]) == cli.EXIT_NOT_RUNNING
    payload = json.loads(capsys.readouterr().out)
    assert payload["server"]["running"] is False
    assert [project["name"] for project in payload["projects"]] == ["x"]
    assert set(payload) >= {"server", "projects", "sessions", "cleanup"}


def test_stop_when_nothing_runs_is_a_success(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["stop"]) == cli.EXIT_OK
    assert "was not running" in capsys.readouterr().out


def test_start_reports_a_failed_ui_build(monkeypatch: pytest.MonkeyPatch) -> None:
    from chassis import buildui

    def fail(**_kwargs: object) -> None:
        raise buildui.BuildFailed("the UI build failed: no space left")

    def launched(*_args: object, **_kwargs: object) -> None:
        pytest.fail("launched with a broken UI")

    monkeypatch.setattr(buildui, "maybe_build", fail)
    monkeypatch.setattr(launcher, "launch", launched)

    assert cli.main(["start"]) == cli.EXIT_ERROR


def test_the_ai_supp_level_comes_from_the_config() -> None:
    from chassis.core import tomlfile, userdirs

    tomlfile.update(
        userdirs.config_dir(),
        userdirs.config_dir() / "config.toml",
        {"server": {"log_level": "ai_supp"}},
    )
    assert userdirs.server_log_level() == "ai_supp"


def test_the_access_log_is_off_above_info() -> None:
    """The uvicorn access log prints the query string, where ?token= and ?code= travel."""
    assert server_cmd.uvicorn_keeps_access_log("info") is True
    assert server_cmd.uvicorn_keeps_access_log("debug") is False
    assert server_cmd.uvicorn_keeps_access_log("ai_supp") is False


def test_chassis_mem_help_says_memory_is_written_in_english(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["mem", "--help"])
    out = " ".join(capsys.readouterr().out.split())

    assert out.count("write English") == 3
