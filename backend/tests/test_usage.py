"""Usage parsing, DeepSeek balance caching and secret hygiene."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.connection import Connection
from chassis.core.config import Settings
from chassis.usage.service import UsageService
from chassis.usage.sources.statusline import parse_statusline_limits

KEY = "secret-deepseek-key-0123456789"
TOKEN = "usage-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8899
NOW_EPOCH = 1_800_000_000.0
NOW = datetime.fromtimestamp(NOW_EPOCH, UTC)
BALANCE = {
    "is_available": True,
    "balance_infos": [
        {"currency": "CNY", "total_balance": "7.90"},
        {"currency": "USD", "total_balance": "1.09"},
    ],
}


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


def _no_probe(connection_id: str) -> float | None:
    raise AssertionError("tests must never reach the real DeepSeek API")


def _inline(job: Callable[[], None]) -> None:
    job()


def build_service(
    tmp_path: Path,
    *,
    statusline_text: str | None = "",
    probe: Callable[[str], float | None] = _no_probe,
    clock: Callable[[], float] | None = None,
    store_file: Path | None = None,
    start: Callable[[Callable[[], None]], None] = _inline,
) -> tuple[UsageService, ConnectionCatalog, Path, Path]:
    key_file = tmp_path / ".keys"
    key_file.write_text(f"export GATEWAY_KEY={KEY}\n", encoding="utf-8", newline="\n")
    statusline = tmp_path / ".statusline-limits"
    if statusline_text is not None:
        statusline.write_text(statusline_text, encoding="utf-8", newline="\n")
    # The statusline file is an opt-in: without text there is no file and no setting.
    opted_in = statusline if statusline_text is not None else None
    # No built-in DeepSeek profile; the tests write the table they need.
    connections = tmp_path / "connections.toml"
    connections.write_text(
        """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
models = ["deepseek-v4-flash"]
enabled = true
endpoint = "https://api.deepseek.com/anthropic"
secret = { ANTHROPIC_AUTH_TOKEN = "GATEWAY_KEY" }
""",
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(connections)
    service = UsageService(
        catalog,
        statusline_file=opted_in,
        balance_probe=probe,
        clock=clock,
        now=lambda: NOW,
        store_file=store_file,
        start=start,
    )
    return service, catalog, key_file, statusline


def connection_map(service: UsageService) -> dict[str, dict]:
    body = service.usage()
    return {entry["connection"]: entry for entry in body["connections"]}


# -- statusline cache ------------------------------------------------------


def test_parse_windows_and_expired_reset() -> None:
    text = f"38.0 {NOW_EPOCH + 3_600:.0f} 12.5 {NOW_EPOCH + 86_400:.0f}\n"

    windows, valid = parse_statusline_limits(text, now=NOW_EPOCH)

    assert valid is True
    assert windows == [
        {
            "name": "5h",
            "used_percentage": 38.0,
            "resets_at": iso(NOW_EPOCH + 3_600),
        },
        {
            "name": "week",
            "used_percentage": 12.5,
            "resets_at": iso(NOW_EPOCH + 86_400),
        },
    ]

    expired, valid = parse_statusline_limits(
        f"38 {NOW_EPOCH - 10:.0f} 12 {NOW_EPOCH + 100:.0f}", now=NOW_EPOCH
    )
    assert valid is True
    assert [window["name"] for window in expired] == ["week"]


def test_parse_invalid_statusline() -> None:
    assert parse_statusline_limits("", now=NOW_EPOCH) == ([], False)
    assert parse_statusline_limits("garbage\n", now=NOW_EPOCH) == ([], False)
    assert parse_statusline_limits("1 nope 2 3", now=NOW_EPOCH) == ([], False)


def test_an_invalid_statusline_file_gives_no_windows(tmp_path: Path) -> None:
    service, _, _, _ = build_service(tmp_path, statusline_text="broken")

    assert "claude-pro" not in connection_map(service)


def test_usage_reads_the_statusline_cache(tmp_path: Path) -> None:
    text = f"38.0 {NOW_EPOCH + 3_600:.0f} 15 {NOW_EPOCH + 86_400:.0f}\n"
    service, _, _, _ = build_service(
        tmp_path, statusline_text=text, probe=lambda connection_id: None
    )

    body = service.usage()

    connections = {entry["connection"]: entry for entry in body["connections"]}
    # a connection without a key reference has no balance row
    assert list(connections) == ["claude-pro"]
    claude = connections["claude-pro"]
    assert claude["kind"] == "windows"
    assert claude["source"] == "claude-limits"
    assert claude["updated_at"] is not None
    assert [window["name"] for window in claude["windows"]] == ["5h", "week"]
    assert claude["windows"][0]["used_percentage"] == 38.0
    assert KEY not in json.dumps(body)


# -- DeepSeek balance ------------------------------------------------------


def test_balance_success_and_cache(tmp_path: Path) -> None:
    calls: list[str] = []
    clock = [0.0]

    # The probe child (a connection id in, a number out) replaces the key fetcher.
    def probe(connection_id: str) -> float | None:
        calls.append(connection_id)
        return 1.09

    service, _, _, _ = build_service(
        tmp_path,
        statusline_text="",
        probe=probe,
        clock=lambda: clock[0],
    )

    first = connection_map(service)["deepseek"]
    second = connection_map(service)["deepseek"]

    assert first["kind"] == "balance"
    assert first["balance_usd"] == 1.09
    assert first["currency"] == "USD"
    assert first["source"] == "deepseek-api"
    assert first["updated_at"] == NOW.isoformat()
    assert "stale" not in first
    assert second == first
    assert calls == ["deepseek"]

    clock[0] = 61.0
    connection_map(service)
    assert len(calls) == 2


def test_balance_failure_keeps_last_good_value(tmp_path: Path) -> None:
    state = {"fail": False}
    clock = [0.0]

    def probe(connection_id: str) -> float | None:
        if state["fail"]:
            raise RuntimeError("network down")
        return 1.09

    service, _, _, _ = build_service(
        tmp_path, statusline_text="", probe=probe, clock=lambda: clock[0]
    )
    good = connection_map(service)["deepseek"]

    state["fail"] = True
    clock[0] = 120.0
    stale = connection_map(service)["deepseek"]

    assert stale["balance_usd"] == 1.09
    assert stale["updated_at"] == good["updated_at"]
    assert stale["stale"] is True


def test_balance_failure_without_history_omits_the_value(tmp_path: Path) -> None:
    def probe(connection_id: str) -> float | None:
        raise RuntimeError("network down")

    service, _, _, _ = build_service(tmp_path, statusline_text="", probe=probe)

    # no figure and nothing known before: no row at all
    assert "deepseek" not in connection_map(service)


def test_balance_missing_key_shows_no_figure(tmp_path: Path) -> None:
    """The child resolves the key; when it has none it answers nothing and no number is shown."""
    calls: list[str] = []
    service, _, _, _ = build_service(
        tmp_path,
        statusline_text="",
        probe=lambda connection_id: calls.append(connection_id) or None,
    )

    assert "deepseek" not in connection_map(service)
    assert calls == ["deepseek"]


# -- API and SDK rate limits ----------------------------------------------


def test_usage_endpoint_never_leaks_secrets(tmp_path: Path) -> None:
    text = f"38.0 {NOW_EPOCH + 3_600:.0f} 15 {NOW_EPOCH + 86_400:.0f}\n"
    service, catalog, key_file, statusline = build_service(
        tmp_path, statusline_text=text, probe=lambda connection_id: 1.09
    )
    settings = Settings(
        root=tmp_path / "project",
        port=PORT,
        state_dir=tmp_path / "state",
        connections_file=tmp_path / "none.toml",
        statusline_file=statusline,
        token=TOKEN,
    )
    app = create_app(settings, catalog=catalog, usage_service=service)

    with TestClient(app, headers=AUTH, base_url=f"http://127.0.0.1:{PORT}") as client:
        response = client.get("/api/usage")

    assert response.status_code == 200
    assert response.json() == service.usage()
    assert KEY not in response.text
    assert "Authorization" not in response.text


def test_without_a_statusline_the_windows_appear_after_a_rate_limit_line(tmp_path: Path) -> None:
    """No file and no config key: nothing before the first line, the windows after it."""
    service, _, _, _ = build_service(tmp_path, statusline_text=None, probe=lambda c: None)
    assert "claude-pro" not in connection_map(service)

    service.record_rate_limit(
        "claude-pro",
        {"rate_limit_type": "five_hour", "utilization": 0.425, "resets_at": int(NOW_EPOCH + 60)},
    )
    service.record_rate_limit("claude-pro", {"rate_limit_type": "unknown", "utilization": 0.1})

    claude = connection_map(service)["claude-pro"]
    assert claude["kind"] == "windows" and claude["source"] == "claude-limits"
    assert claude["windows"] == [
        {"name": "5h", "used_percentage": 42.5, "resets_at": iso(NOW_EPOCH + 60)}
    ]
    assert "stale" not in claude
    assert "deepseek" not in connection_map(service)


def test_the_windows_come_from_the_harness_row_not_from_a_connection_id(tmp_path: Path) -> None:
    """A second Claude Code connection on the subscription has its own windows; one with another
    endpoint has none."""
    service, catalog, _, _ = build_service(tmp_path, statusline_text=None, probe=lambda c: None)
    catalog.connections_file.write_text(
        '[connections.work]\nlabel = "Work"\nharness = "claude-code"\nenabled = true\n'
        '[connections.gateway]\nlabel = "Gateway"\nharness = "claude-code"\nenabled = true\n'
        'endpoint = "https://gateway.example.test/anthropic"\n',
        encoding="utf-8",
        newline="\n",
    )
    for connection_id in ("work", "gateway"):
        service.record_rate_limit(
            connection_id, {"rate_limit_type": "five_hour", "utilization": 0.1}
        )

    rows = connection_map(service)
    assert rows["work"]["label"] == "Work"
    assert "gateway" not in rows


# -- last known figures kept on disk ----------------------------------------


def saved_service(
    tmp_path: Path,
    statusline: str | None,
    probe: Callable[[str], float | None] = _no_probe,
    start: Callable[[Callable[[], None]], None] = _inline,
) -> UsageService:
    service, catalog, key_file, statusline_file = build_service(
        tmp_path,
        statusline_text=statusline,
        probe=probe,
        store_file=tmp_path / "state" / "usage.json",
        start=start,
    )
    return UsageService(
        catalog,
        statusline_file=statusline_file if statusline is not None else None,
        balance_probe=probe,
        now=lambda: NOW,
        store_file=tmp_path / "state" / "usage.json",
        start=start,
    )


def test_last_windows_survive_when_the_statusline_file_disappears(tmp_path: Path) -> None:
    text = f"38.0 {NOW_EPOCH + 3_600:.0f} 15 {NOW_EPOCH + 86_400:.0f}\n"
    first = saved_service(tmp_path, text, probe=lambda connection_id: 1.09)
    assert "stale" not in connection_map(first)["claude-pro"]
    assert (tmp_path / "state" / "usage.json").exists()

    # New process, source gone: the saved figures come back, marked stale.
    (tmp_path / ".statusline-limits").unlink()
    again = saved_service(tmp_path, None, probe=lambda connection_id: 1.09)
    claude = connection_map(again)["claude-pro"]
    assert claude["stale"] is True
    assert [w["name"] for w in claude["windows"]] == ["5h", "week"]
    assert claude["windows"][0]["used_percentage"] == 38.0


def test_new_figures_always_overwrite_the_saved_ones(tmp_path: Path) -> None:
    first = saved_service(tmp_path, f"38.0 {NOW_EPOCH + 3_600:.0f} 15 {NOW_EPOCH + 86_400:.0f}\n")
    first.usage()
    (tmp_path / ".statusline-limits").write_text(
        f"61.0 {NOW_EPOCH + 3_600:.0f} 20 {NOW_EPOCH + 86_400:.0f}\n",
        encoding="utf-8",
        newline="\n",
    )
    first.usage()
    saved = json.loads((tmp_path / "state" / "usage.json").read_text(encoding="utf-8"))
    assert {w["name"]: w["used_percentage"] for w in saved["windows"]["claude-pro"]["items"]} == {
        "5h": 61.0,
        "week": 20.0,
    }


def test_sdk_rate_limit_events_are_saved_too(tmp_path: Path) -> None:
    service = saved_service(tmp_path, None)
    service.record_rate_limit(
        "claude-pro",
        {"rate_limit_type": "five_hour", "utilization": 0.42, "resets_at": NOW_EPOCH + 600},
    )
    again = saved_service(tmp_path, None)
    claude = connection_map(again)["claude-pro"]
    assert claude["stale"] is True
    assert claude["windows"][0]["name"] == "5h"
    assert claude["windows"][0]["used_percentage"] == 42.0


def test_balance_is_kept_across_restarts_and_marked_stale_when_the_api_fails(
    tmp_path: Path,
) -> None:
    saved_service(tmp_path, None, probe=lambda connection_id: 1.09).usage()

    def down(connection_id: str) -> float | None:
        raise OSError("offline")

    again = saved_service(tmp_path, None, probe=down)
    deepseek = connection_map(again)["deepseek"]
    assert deepseek["balance_usd"] == 1.09
    assert deepseek["stale"] is True


def test_the_acp_adapters_rate_limit_info_fills_both_windows(tmp_path: Path) -> None:
    from chassis.engines.profiles.claude import rate_limit_lines

    service, _, _, _ = build_service(tmp_path, statusline_text="", probe=lambda connection_id: None)
    info = {
        "status": "allowed",
        "rateLimitType": "five_hour",
        "unifiedWindows": {
            "five_hour": {
                "utilization": 0.33,
                "resetsAt": int(NOW_EPOCH + 60),
                "status": "allowed",
            },
            "seven_day": {
                "utilization": 0.47,
                "resetsAt": int(NOW_EPOCH + 90),
                "status": "allowed",
            },
        },
    }
    for line in rate_limit_lines(info):
        service.record_rate_limit("claude-pro", line)

    windows = connection_map(service)["claude-pro"]["windows"]
    assert [(w["name"], w["used_percentage"]) for w in windows] == [
        ("5h", 33.0),
        ("week", 47.0),
    ]


# -- background refresh ----------------------------------------------------


CLI_CONNECTIONS = """
[connections.oc]
label = "OpenCode"
harness = "opencode"
enabled = true

[connections.agy]
label = "Antigravity"
harness = "antigravity"
enabled = true
"""


def test_usage_answers_at_once_and_refreshes_in_the_background(tmp_path: Path) -> None:
    saved_service(tmp_path, None, probe=lambda connection_id: 1.09).usage()
    jobs: list[Callable[[], None]] = []
    service = saved_service(tmp_path, None, probe=lambda connection_id: 2.5, start=jobs.append)

    pending = service.usage()

    assert pending["refreshing"] is True
    assert len(jobs) == 1
    row = {entry["connection"]: entry for entry in pending["connections"]}["deepseek"]
    assert row["balance_usd"] == 1.09
    assert row["stale"] is True

    jobs[0]()
    after = service.usage()
    assert after["refreshing"] is False
    row = {entry["connection"]: entry for entry in after["connections"]}["deepseek"]
    assert row["balance_usd"] == 2.5
    assert "stale" not in row
    assert len(jobs) == 1


def test_a_job_that_ends_while_the_rows_are_built_is_asked_about_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old figure never goes out as the final one."""
    jobs: list[Callable[[], None]] = []
    service = saved_service(tmp_path, None, probe=lambda connection_id: 2.5, start=jobs.append)
    entry = service._balance.entry

    def entry_then_the_job_ends(connection: Connection) -> dict | None:
        row = entry(connection)
        jobs[0]()
        return row

    monkeypatch.setattr(service._balance, "entry", entry_then_the_job_ends)
    assert service.usage() == {"connections": [], "refreshing": True}


def test_a_second_usage_while_a_job_is_pending_starts_no_second_job(tmp_path: Path) -> None:
    jobs: list[Callable[[], None]] = []
    service, _, _, _ = build_service(
        tmp_path, statusline_text="", probe=lambda connection_id: 1.09, start=jobs.append
    )

    first = service.usage()
    second = service.usage()

    assert first["refreshing"] is True
    assert second["refreshing"] is True
    assert len(jobs) == 1
    jobs[0]()
    assert service.usage()["refreshing"] is False


def test_a_failing_source_does_not_stop_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connections = tmp_path / "connections.toml"
    connections.write_text(
        '[connections.oc]\nlabel = "OpenCode"\nharness = "opencode"\nenabled = true\n'
        '[connections.deepseek]\nlabel = "DeepSeek"\nharness = "claude-code"\nenabled = true\n'
        'endpoint = "https://api.deepseek.com/anthropic"\n',
        encoding="utf-8",
        newline="\n",
    )
    calls: list[str] = []
    jobs: list[Callable[[], None]] = []
    service = UsageService(
        ConnectionCatalog(connections),
        balance_probe=lambda connection_id: calls.append(connection_id) or 1.09,
        store_file=tmp_path / "state" / "usage.json",
        start=jobs.append,
    )

    def explode() -> None:
        raise RuntimeError("secret-message")

    monkeypatch.setattr(service._stats, "_read_go", explode)

    service.usage()
    assert len(jobs) == 1
    jobs[0]()

    assert calls == ["deepseek"]
    assert service.usage()["refreshing"] is False


def test_opencode_and_antigravity_figures_survive_a_restart(tmp_path: Path) -> None:
    from chassis.usage.sources.antigravity import AntigravityUsageSource
    from chassis.usage.sources.opencode import OpenCodeStatsSource
    from chassis.usage.store import UsageStore

    path = tmp_path / "state" / "usage.json"
    store = UsageStore(path)
    windows = [{"name": "5h", "used_percentage": 12.0, "resets_at": None}]
    OpenCodeStatsSource(store, read_go=lambda: (windows, None), read=lambda: None).refresh(
        Connection(id="oc", label="OpenCode", harness="opencode")
    )
    agy_windows = [{"name": "5h", "used_percentage": 2, "resets_at": None}]
    AntigravityUsageSource(store, read=lambda: agy_windows).refresh(
        Connection(id="agy", label="Antigravity", harness="antigravity")
    )
    connections = tmp_path / "connections.toml"
    connections.write_text(CLI_CONNECTIONS, encoding="utf-8", newline="\n")
    jobs: list[Callable[[], None]] = []

    service = UsageService(ConnectionCatalog(connections), store_file=path, start=jobs.append)
    body = service.usage()

    assert body["refreshing"] is True
    rows = {entry["connection"]: entry for entry in body["connections"]}
    assert rows["oc"]["kind"] == "windows"
    assert rows["oc"]["windows"] == windows
    assert rows["oc"]["stale"] is True
    assert rows["agy"]["windows"] == agy_windows
    assert rows["agy"]["stale"] is True


def test_a_malformed_saved_entry_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "state" / "usage.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "opencode": {
                    "cli": {
                        "value": {"kind": "windows", "source": "opencode-go", "windows": "x"},
                        "go_missing": None,
                    }
                },
                "antigravity": {"cli": {"windows": [{"name": "5h"}]}},
            }
        ),
        encoding="utf-8",
    )
    connections = tmp_path / "connections.toml"
    connections.write_text(CLI_CONNECTIONS, encoding="utf-8", newline="\n")
    jobs: list[Callable[[], None]] = []

    service = UsageService(ConnectionCatalog(connections), store_file=path, start=jobs.append)
    body = service.usage()

    assert body["connections"] == []
