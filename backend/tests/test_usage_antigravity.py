"""Antigravity usage source: the four windows ``agy usage`` prints."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from chassis.connections.connection import Connection
from chassis.usage.sources import antigravity
from chassis.usage.sources.antigravity import (
    AntigravityUsageSource,
    parse_usage,
    read_antigravity_usage,
)
from chassis.usage.store import UsageStore

#: Real output of `agy usage`, 2026-12-11.
FIXTURE = (
    "Gemini Models\tWeekly Limit Remaining\t93%\t2026-12-13T19:09:11Z\n"
    "Gemini Models\tFive Hour Limit Remaining\t98%\t2026-12-11T12:50:41Z\n"
    "Claude and GPT models\tWeekly Limit Remaining\t100%\t\n"
    "Claude and GPT models\tFive Hour Limit Remaining\t100%\t\n"
)
CONNECTION = Connection(id="agy", label="Antigravity", harness="antigravity")


def _fake(
    monkeypatch: pytest.MonkeyPatch, *, code: int = 0, stdout: str = FIXTURE
) -> list[tuple[list[str], dict[str, Any]]]:
    seen: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.setattr(antigravity, "resolve_executable", lambda name: name)

    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append((command, kwargs))
        return subprocess.CompletedProcess(command, code, stdout=stdout, stderr="")

    monkeypatch.setattr(antigravity.subprocess, "run", run)
    return seen


def test_the_four_windows_are_parsed() -> None:
    windows = {window["name"]: window for window in parse_usage(FIXTURE)}

    assert windows["5h"] == {
        "name": "5h",
        "used_percentage": 2,
        "resets_at": "2026-12-11T12:50:41Z",
    }
    assert windows["week"] == {
        "name": "week",
        "used_percentage": 7,
        "resets_at": "2026-12-13T19:09:11Z",
    }
    assert windows["other-5h"] == {"name": "other-5h", "used_percentage": 0, "resets_at": None}
    assert windows["other-week"] == {
        "name": "other-week",
        "used_percentage": 0,
        "resets_at": None,
    }
    assert len(windows) == 4


def test_garbage_lines_are_ignored() -> None:
    text = (
        "not a window\n"
        "Gemini Models\tOther window\t4%\t\n"
        "Gemini Models\tWeekly Limit Remaining\tnan\t\n"
        "Gemini Models\tWeekly Limit Remaining\t90%\t\n"
        "\n"
    )

    assert parse_usage(text) == [{"name": "week", "used_percentage": 10, "resets_at": None}]


def test_a_signed_out_run_gives_no_row(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _fake(monkeypatch, code=1, stdout="Error: Please sign in to view account usage.\n")
    source = AntigravityUsageSource(UsageStore())

    assert read_antigravity_usage() is None
    source.refresh(CONNECTION)
    assert source.entry(CONNECTION) is None
    command, kwargs = seen[-1]
    assert command == ["agy", "usage"]
    assert kwargs["timeout"] == 8.0 and kwargs["stdin"] is subprocess.DEVNULL


def test_the_row_has_the_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch)
    source = AntigravityUsageSource(UsageStore())

    source.refresh(CONNECTION)
    row = source.entry(CONNECTION)

    assert row is not None
    assert row["kind"] == "windows" and row["source"] == "antigravity-quota"
    assert row["connection"] == "agy" and row["label"] == "Antigravity"
    assert row["updated_at"] is None
    assert [window["name"] for window in row["windows"]] == [
        "week",
        "5h",
        "other-week",
        "other-5h",
    ]
    assert "stale" not in row


def test_the_last_good_windows_stay_stale() -> None:
    now = [0.0]
    answers: list[list[dict[str, Any]] | None] = [
        [{"name": "5h", "used_percentage": 2, "resets_at": None}],
        None,
    ]
    source = AntigravityUsageSource(
        UsageStore(), read=lambda: answers[0], clock=lambda: now[0], ttl_s=10
    )
    source.refresh(CONNECTION)

    first = source.entry(CONNECTION)
    assert first is not None and "stale" not in first
    answers[0] = None
    now[0] = 5  # cached: no new call
    assert not source.due(CONNECTION)
    cached = source.entry(CONNECTION)
    assert cached is not None and "stale" not in cached
    now[0] = 20
    assert source.due(CONNECTION)
    source.refresh(CONNECTION)
    stale = source.entry(CONNECTION)
    assert stale is not None and stale["stale"] is True
    assert stale["windows"] == [{"name": "5h", "used_percentage": 2, "resets_at": None}]


def test_figures_come_back_stale_and_a_malformed_entry_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "usage.json"
    windows = [{"name": "5h", "used_percentage": 2, "resets_at": None}]
    source = AntigravityUsageSource(UsageStore(path), read=lambda: windows)
    source.refresh(CONNECTION)

    again = AntigravityUsageSource(UsageStore(path), read=lambda: None)
    row = again.entry(CONNECTION)
    assert row is not None
    assert row["stale"] is True
    assert row["windows"] == windows

    path.write_text('{"antigravity": {"cli": {"windows": "bad"}}}', encoding="utf-8")
    malformed = AntigravityUsageSource(UsageStore(path), read=lambda: None)
    assert malformed.entry(CONNECTION) is None
