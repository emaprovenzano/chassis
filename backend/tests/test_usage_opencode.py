"""OpenCode usage source: Go windows first, ``opencode stats`` as the fallback."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from chassis.connections.connection import Connection
from chassis.usage.sources import opencode
from chassis.usage.sources.opencode import (
    MISSING_CONSOLE,
    MISSING_PLAN,
    OpenCodeStatsSource,
    read_opencode_go_usage,
)
from chassis.usage.store import UsageStore

GO_PAYLOAD = {
    "location": {"directory": "/home/x"},
    "data": {
        "workspace": {
            "id": "org_SECRET",
            "name": "SECRET-NAME",
            "usageURL": "https://x/org_SECRET",
        },
        "go": {
            "rolling": {"percent": 0, "limited": False, "resetsAt": 1795040719874},
            "weekly": {"percent": 40.5, "limited": False, "resetsAt": 1795392000000},
            "monthly": {"percent": 11, "limited": True, "resetsAt": 1795247663000},
        },
        "budgets": [],
    },
}
STATS = {"sessions": 3, "prompts": 9, "tokens_in": 1, "tokens_out": 2, "cost_usd": 0.5}
CONNECTION = Connection(id="oc", label="OpenCode", harness="opencode")


class FakeRun:
    """A fake ``subprocess.run``: answers per command, or raises."""

    def __init__(self, go: Any = None, stats: Any = None, error: Exception | None = None) -> None:
        self.go, self.stats, self.error = go, stats, error

    def __call__(self, command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if self.error is not None:
            raise self.error
        if "api" in command:
            assert command == [
                "opencode",
                "--standalone",
                "api",
                "GET",
                "/api/experimental/usage/limits",
            ]
        out = self.go if "api" in command else self.stats
        text = out if isinstance(out, str) else json.dumps(out)
        return subprocess.CompletedProcess(command, 0, stdout=text, stderr="")


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(opencode, "resolve_executable", lambda name: name)

    def install(fake: FakeRun) -> None:
        monkeypatch.setattr(opencode.subprocess, "run", fake)

    return install


def test_go_windows_keep_only_numbers(run: Any) -> None:
    run(FakeRun(go=GO_PAYLOAD))
    windows = read_opencode_go_usage()[0]
    assert windows is not None
    assert [w["name"] for w in windows] == ["5h", "week", "month"]
    assert windows[1]["used_percentage"] == 40.5
    assert windows[2]["used_percentage"] == 100.0  # limited: at limit
    assert windows[0]["resets_at"].startswith("2026-")
    assert "SECRET" not in json.dumps(windows)


def test_404_or_no_go_gives_none(run: Any) -> None:
    run(FakeRun(go="HTTP 404 Not Found"))
    assert read_opencode_go_usage()[0] is None
    run(FakeRun(go={"data": {"go": None}}))
    assert read_opencode_go_usage()[0] is None


def test_malformed_output(run: Any) -> None:
    run(FakeRun(go={"data": {"go": {"rolling": {"percent": "x"}, "weekly": 3}}}))
    assert read_opencode_go_usage()[0] is None
    run(FakeRun(go="[1, 2"))
    assert read_opencode_go_usage()[0] is None


def test_timeout_and_missing_command(run: Any) -> None:
    run(FakeRun(error=subprocess.TimeoutExpired("opencode", 8)))
    assert read_opencode_go_usage()[0] is None
    assert opencode.read_opencode_stats() is None
    run(FakeRun(error=FileNotFoundError()))
    assert read_opencode_go_usage()[0] is None


def test_a_gone_console_login_is_not_a_missing_plan(run: Any) -> None:
    run(FakeRun(go="error: OpencodeConsole.SignedOut"))
    assert read_opencode_go_usage() == (None, MISSING_CONSOLE)
    run(FakeRun(go={"data": {"go": None}}))
    assert read_opencode_go_usage() == (None, MISSING_PLAN)
    run(FakeRun(go="HTTP 404 Not Found"))
    assert read_opencode_go_usage() == (None, None)


def test_source_shows_go_windows() -> None:
    source = OpenCodeStatsSource(
        UsageStore(), read_go=lambda: ([{"name": "5h"}], None), read=lambda: STATS
    )
    assert source.due(CONNECTION)
    source.refresh(CONNECTION)
    row = source.entry(CONNECTION)
    assert row is not None
    assert row["kind"] == "windows" and row["windows"] == [{"name": "5h"}]
    assert row["connection"] == "oc" and "stale" not in row


def test_source_falls_back_to_stats() -> None:
    source = OpenCodeStatsSource(
        UsageStore(), read_go=lambda: (None, MISSING_PLAN), read=lambda: STATS
    )
    source.refresh(CONNECTION)
    row = source.entry(CONNECTION)
    assert row is not None
    assert row["kind"] == "stats" and row["sessions"] == 3
    # Why the Go windows are missing travels with the row.
    assert row["go_missing"] == MISSING_PLAN


def test_last_good_figures_stay_stale() -> None:
    now = [0.0]
    answers: list[tuple[list[dict[str, Any]] | None, str | None]] = [
        ([{"name": "5h"}], None),
        (None, None),
    ]
    source = OpenCodeStatsSource(
        UsageStore(),
        read_go=lambda: answers[0],
        read=lambda: None,
        clock=lambda: now[0],
        ttl_s=10,
    )
    source.refresh(CONNECTION)
    first = source.entry(CONNECTION)
    assert first is not None and "stale" not in first
    answers[0] = (None, None)
    now[0] = 5  # cached: no new call
    assert not source.due(CONNECTION)
    cached = source.entry(CONNECTION)
    assert cached is not None and "stale" not in cached
    now[0] = 20
    assert source.due(CONNECTION)
    source.refresh(CONNECTION)
    stale = source.entry(CONNECTION)
    assert stale is not None and stale["kind"] == "windows" and stale["stale"] is True


def test_two_connections_on_the_opencode_source_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.connections.catalog import ConnectionCatalog
    from chassis.usage.service import UsageService

    connections = tmp_path / "connections.toml"
    connections.write_text(
        '[connections.one]\nlabel = "One"\nharness = "opencode"\nenabled = true\n'
        '[connections.two]\nlabel = "Two"\nharness = "opencode"\nenabled = true\n',
        encoding="utf-8",
        newline="\n",
    )
    calls: list[list[str]] = []
    monkeypatch.setattr(opencode, "resolve_executable", lambda name: name)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(GO_PAYLOAD), stderr="")

    monkeypatch.setattr(opencode.subprocess, "run", fake_run)
    jobs: list[Any] = []
    # the service runs one job; the test runs it explicitly
    service = UsageService(
        ConnectionCatalog(connections),
        store_file=tmp_path / "usage.json",
        start=jobs.append,
    )

    body = service.usage()
    assert body["refreshing"] is True
    assert len(jobs) == 1
    jobs[0]()

    assert calls == [["opencode", "--standalone", "api", "GET", "/api/experimental/usage/limits"]]
    rows = {entry["connection"]: entry for entry in service.usage()["connections"]}
    assert [w["name"] for w in rows["one"]["windows"]] == ["5h", "week", "month"]
    assert [w["name"] for w in rows["two"]["windows"]] == ["5h", "week", "month"]


def test_figures_come_back_stale_and_a_malformed_entry_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "usage.json"
    store = UsageStore(path)
    windows = [{"name": "5h", "used_percentage": 12.0, "resets_at": None}]
    source = OpenCodeStatsSource(store, read_go=lambda: (windows, None), read=lambda: STATS)
    source.refresh(CONNECTION)

    again = OpenCodeStatsSource(UsageStore(path), read_go=lambda: (None, None), read=lambda: STATS)
    row = again.entry(CONNECTION)
    assert row is not None
    assert row["stale"] is True
    assert row["windows"] == windows

    path.write_text(
        json.dumps({"opencode": {"cli": {"value": {"kind": "windows"}, "go_missing": None}}}),
        encoding="utf-8",
    )
    malformed = OpenCodeStatsSource(
        UsageStore(path), read_go=lambda: (None, None), read=lambda: STATS
    )
    assert malformed.entry(CONNECTION) is None


def test_usage_commands_run_in_the_neutral_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.core import userdirs
    from chassis.usage.sources import antigravity

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(opencode, "resolve_executable", lambda name: name)
    monkeypatch.setattr(antigravity, "resolve_executable", lambda name: name)
    seen: list[object] = []

    def run(command, **kwargs):  # noqa: ANN001, ANN202
        seen.append(kwargs.get("cwd"))
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="")

    monkeypatch.setattr(opencode.subprocess, "run", run)
    monkeypatch.setattr(antigravity.subprocess, "run", run)

    opencode.read_opencode_stats()
    opencode.read_opencode_go_usage()
    antigravity.read_antigravity_usage()

    assert len(seen) == 3 and set(seen) == {userdirs.neutral_dir()}
