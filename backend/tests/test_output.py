"""Command output: status words, colour only on a TTY, errors on stderr, JSON untouched."""

from __future__ import annotations

import io
import json

import pytest

from chassis.commands import output


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)


def test_no_colour_when_the_stream_is_not_a_terminal(capsys: pytest.CaptureFixture[str]) -> None:
    output.emit([("ok", "server", "running")])
    out = capsys.readouterr().out
    assert out == "ok      server  running\n"


def test_colour_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _Tty()
    monkeypatch.setattr(output.sys, "stdout", stream)
    output.emit([("warn", "server", "check")])
    painted = stream.getvalue()
    assert "\x1b[33m" in painted and painted.endswith("check\n")


def test_no_color_environment_variable_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _Tty()
    monkeypatch.setattr(output.sys, "stdout", stream)
    monkeypatch.setenv("NO_COLOR", "1")
    output.emit([("ok", "server", "fine")])
    assert "\x1b[" not in stream.getvalue()


def test_labels_share_one_width(capsys: pytest.CaptureFixture[str]) -> None:
    output.emit([("ok", "a", "1"), ("warn", "long-label", "2")])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok      a         ") and lines[1].startswith("warn    long-label  ")


def test_error_lines_go_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    output.emit([("ok", "project", "fine"), ("error", "project", "broken")])
    captured = capsys.readouterr()
    assert "broken" in captured.err and "broken" not in captured.out
    assert "fine" in captured.out and "fine" not in captured.err


def test_table_aligns_columns(capsys: pytest.CaptureFixture[str]) -> None:
    output.table(("ID", "STATE"), [("S-1", "running"), ("S-1000", "stale")])
    assert capsys.readouterr().out.splitlines() == [
        "ID      STATE",
        "S-1     running",
        "S-1000  stale",
    ]


def test_json_is_machine_readable(capsys: pytest.CaptureFixture[str]) -> None:
    output.emit_json({"server": {"running": True}, "n": 1})
    assert json.loads(capsys.readouterr().out) == {"server": {"running": True}, "n": 1}


def test_a_line_helper_builds_the_same_shape() -> None:
    assert output.line("warn", "init", "check this") == "warn    init  check this"


def test_progress_is_one_erased_line_on_a_terminal() -> None:
    stream = _Tty()
    progress = output.Progress(stream)
    progress.step("checking x…")
    assert stream.getvalue() == "\r\x1b[Kchecking x…"
    progress.clear()
    assert stream.getvalue() == "\r\x1b[Kchecking x…\r\x1b[K"


def test_progress_says_nothing_off_a_terminal() -> None:
    stream = io.StringIO()
    progress = output.Progress(stream)
    progress.step("checking x…")
    progress.clear()
    assert stream.getvalue() == ""


def test_emit_keeps_one_label_width_across_calls(capsys: pytest.CaptureFixture[str]) -> None:
    output.emit([("ok", "app", "first")], label_width=5)
    output.emit([("ok", "login", "second")], label_width=5)
    assert capsys.readouterr().out.splitlines() == [
        "ok      app    first",
        "ok      login  second",
    ]
