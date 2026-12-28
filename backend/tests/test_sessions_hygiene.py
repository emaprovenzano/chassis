"""Session list and safe close: the states, what cleanup touches, the CLI on top of it."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from chassis import cli
from chassis.commands import common
from chassis.core import userdirs
from chassis.runs.registry import RunRegistry
from chassis.sessions import hygiene

# A fixed clock, so ages and staleness are computed and never measured. It must be close to the
# real time: the CLI reads the wall clock and the run files carry real mtimes.
NOW = time.time() - 60
OLD = NOW - hygiene.STALE_AFTER_S - 100


def add_run(registry: RunRegistry, run_id: str, *, written: float = NOW, **fields: Any) -> Path:
    """A run meta on disk, with its mtime pinned to *written*."""
    meta = {
        "run_id": run_id,
        "task": run_id,
        "kind": "session",
        "connection": "p",
        "model": "m",
        "cwd": "/tmp",
        "status": "running",
        "started_at": "2026-10-24T08:00:00+00:00",
        "ended_at": None,
        **fields,
    }
    registry.runs_dir.mkdir(parents=True, exist_ok=True)
    path = registry.runs_dir / f"{run_id}.meta.json"
    path.write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    os.utime(path, (written, written))
    return path


def one(registry: RunRegistry, run_id: str = "T-1") -> hygiene.Row:
    rows = hygiene.collect([("proj", "proj-1", registry)], now=NOW)
    return next(row for row in rows if row.id == run_id)


# -- states ------------------------------------------------------------------


def test_an_old_running_run_is_stale(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", written=OLD)
    row = one(registry)
    assert row.state == "stale" and row.kind == "session" and row.project == "proj"


def test_a_running_run_that_just_wrote_is_running(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", written=NOW - 60)
    assert one(registry).state == "running"


def test_a_run_whose_process_is_gone_is_orphan(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", pid=999_999_999)
    assert one(registry).state == "orphan"


def test_a_finished_run_alone_is_finished(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", status="done")
    assert one(registry).state == "finished"


def test_waiting_and_idle_run_states(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", status="waiting_approval")
    add_run(registry, "T-2", status="idle")
    states = {row.id: row.state for row in hygiene.collect([("proj", "proj-1", registry)], now=NOW)}
    assert states == {"T-1": "waiting", "T-2": "idle"}


def test_cleanup_and_counts_cover_stale_and_orphans(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", written=OLD)  # stale
    add_run(registry, "T-2", written=NOW)  # running
    add_run(registry, "T-3", status="done")  # finished
    rows = hygiene.collect([("proj", "proj-1", registry)], now=NOW)
    assert {row.id for row in hygiene.cleanup(rows)} == {"T-1"}
    assert hygiene.counts(rows) == {"stale": 1, "running": 1, "finished": 1}


# -- closing -----------------------------------------------------------------


def _rows(registry: RunRegistry) -> list[hygiene.Row]:
    return hygiene.collect([("proj", "proj-1", registry)], now=NOW)


def test_an_sdk_session_is_closed_by_the_server_not_by_killing_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="session", pid=os.getpid())
    calls: list[tuple[int, str, str]] = []

    def stop(port: int, project_id: str, run_id: str, _state: Path) -> tuple[bool, str]:
        calls.append((port, project_id, run_id))
        return True, "http 200"

    monkeypatch.setattr(hygiene, "_stop_over_http", stop)
    result = hygiene.close(_rows(registry), port=8765, state_dir=tmp_path)[0]
    assert result.ok and result.action == "closed"
    assert calls == [(8765, "proj-1", "T-1")]


def test_an_sdk_session_without_a_running_server_says_what_to_do(
    tmp_path: Path,
) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="session", pid=os.getpid())
    result = hygiene.close(_rows(registry), port=None, state_dir=tmp_path)[0]
    assert result.ok is False and "chassis start" in (result.reason or "")


def test_an_external_session_is_read_only(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="external", status="done")
    result = hygiene.close(_rows(registry), state_dir=tmp_path)[0]
    assert result.ok is False and "read-only" in (result.reason or "")


def test_an_orphan_run_without_a_process_is_only_marked_finished(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="worker", status="running", pid=999_999_999, written=OLD)
    result = hygiene.close(_rows(registry), state_dir=tmp_path)[0]
    assert (result.action, result.ok) == ("marked", True)
    meta = json.loads((registry.runs_dir / "T-1.meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "done" and meta["live"] is False


# -- the CLI -----------------------------------------------------------------


def register(root: Path) -> None:
    """Make a project visible to the global commands (``status`` has no ``--root``)."""
    from chassis.projects.repository import ProjectRegistry

    ProjectRegistry(userdirs.projects_file()).add(root)


def _project(
    base: Path, run_id: str = "T-1", *, written: float = OLD, **fields: Any
) -> tuple[Path, RunRegistry]:
    """A discoverable project whose runs live in ``.chassis``."""
    root = base / "proj"
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-hygiene-1"\n', encoding="utf-8", newline="\n"
    )
    from chassis.core.discovery import state_dir_for

    runs = state_dir_for(root, root / ".chassis") / "runs"
    runs.mkdir(parents=True)
    registry = RunRegistry(runs)
    add_run(registry, run_id, written=written, **fields)
    return root, registry


def test_cli_sessions_lists_the_rows(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root, _ = _project(tmp_path)
    assert cli.main(["sessions", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "T-1" in out and "stale" in out and "p" in out


def test_cli_sessions_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root, _ = _project(tmp_path)
    assert cli.main(["sessions", "--root", str(root), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in payload] == ["T-1"]
    assert payload[0]["state"] == "stale" and payload[0]["project"] == "p"


def test_cli_sessions_close_dry_run_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, registry = _project(tmp_path)
    assert cli.main(["sessions", "close", "--stale", "--dry-run", "--root", str(root)]) == 0
    assert "dry run" in capsys.readouterr().out
    meta = json.loads((registry.runs_dir / "T-1.meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "running"


def test_cli_sessions_close_an_unknown_id_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _ = _project(tmp_path)
    assert cli.main(["sessions", "close", "nope", "--root", str(root)]) == cli.EXIT_ERROR
    assert "no session" in capsys.readouterr().err


def test_cli_sessions_close_needs_a_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _ = _project(tmp_path)
    assert cli.main(["sessions", "close", "--root", str(root)]) == cli.EXIT_USAGE
    assert "--stale" in capsys.readouterr().err


def test_cli_sessions_close_all_asks_unless_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    root, _ = _project(tmp_path)
    monkeypatch.setattr(common, "confirm", lambda _question: False)
    assert cli.main(["sessions", "close", "--all", "--root", str(root)]) == cli.EXIT_ERROR
    assert "not closed" in capsys.readouterr().out


def test_the_cleanup_note_words_each_kind_of_orphan(tmp_path: Path) -> None:
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-2", written=OLD, pid=999_999_999)  # its process is gone
    add_run(registry, "T-3", written=OLD)  # still marked running, silent for too long

    note = hygiene.cleanup_note(hygiene.collect([("p", "p-1", registry)], now=NOW))

    assert note == "1 stale, 1 orphan run (process gone)"


def live_sessions(state: Path) -> dict[str, float]:
    """The sessions the server would still accept, whatever the file shape is."""
    from chassis.core.auth import SessionStore

    return SessionStore(state)._load()  # noqa: SLF001 - the point is what is stored


def test_closing_an_sdk_session_revokes_the_login_it_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No permanent browser session is left behind: sessions.json is unchanged after a close."""
    import urllib.request

    from chassis.core.auth import SessionStore

    state = tmp_path / "state"
    state.mkdir()
    store = SessionStore(state)
    browser = store.create()  # the user's own logged-in browser
    before = json.loads((state / "sessions.json").read_text(encoding="utf-8"))
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="session", pid=os.getpid())

    seen: list[str] = []

    class Response:
        status = 200

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *_exc: object) -> bool:
            return False

    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None) -> Response:
        cookie = request.headers.get("Cookie") or ""
        secret = cookie.split("=", 1)[1]
        assert store.valid(secret)  # valid for this one request
        seen.append(secret)
        return Response()

    class Direct:
        def open(self, request: urllib.request.Request, timeout: float | None = None) -> Response:
            return fake_urlopen(request, timeout)

    monkeypatch.setattr(hygiene, "_DIRECT", Direct())

    result = hygiene.close(_rows(registry), port=8765, state_dir=state)[0]

    assert result.ok and result.action == "closed"
    assert len(seen) == 1
    assert store.valid(seen[0]) is False  # the throw-away login is gone
    assert store.valid(browser) is True  # the real one is not
    assert json.loads((state / "sessions.json").read_text(encoding="utf-8")) == before


def test_a_failed_close_still_revokes_its_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import urllib.error

    state = tmp_path / "state"
    state.mkdir()
    before = live_sessions(state)
    registry = RunRegistry(tmp_path / "runs")
    add_run(registry, "T-1", kind="session", pid=os.getpid())

    def boom(*_args: object, **_kwargs: object) -> None:
        raise urllib.error.URLError("server down")

    class Direct:
        def open(self, *_args: object, **_kwargs: object) -> None:
            boom()

    monkeypatch.setattr(hygiene, "_DIRECT", Direct())

    result = hygiene.close(_rows(registry), port=8765, state_dir=state)[0]

    assert result.ok is False
    assert live_sessions(state) == before == {}


def test_the_age_column_says_how_old_the_run_is(tmp_path: Path) -> None:
    """A run that ended five days ago is 5 days old, not 56 s (its duration)."""
    registry = RunRegistry(tmp_path / "runs")
    five_days = 5 * 24 * 3600
    ended = datetime.fromtimestamp(NOW - five_days, UTC)
    add_run(
        registry,
        "T-1",
        status="done",
        started_at=(ended - timedelta(seconds=56)).isoformat(),
        ended_at=ended.isoformat(),
        written=NOW - five_days,
    )
    row = hygiene.collect([("p", "p-1", registry)], now=NOW)[0]
    assert row.state == "finished"
    assert abs(row.age_s - five_days) < 2


def test_cli_says_which_project_it_looked_at_when_there_is_nothing_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _ = _project(tmp_path, written=time.time())  # a running run: nothing stale

    assert cli.main(["sessions", "close", "--stale", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "project p" in out
    assert "use --all for every project" in out

    register(root)
    assert cli.main(["sessions", "close", "--stale", "--all"]) == 0
    out = capsys.readouterr().out
    assert "project(s)" in out
    assert "use --all" not in out


def test_a_stop_never_goes_through_the_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The CLI's cookie goes straight to 127.0.0.1: a proxy on this machine never sees it."""
    import socket
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - the name http.server calls
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    proxy_port = closed.getsockname()[1]
    closed.close()
    for name in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{proxy_port}")
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy_port}")
    state = tmp_path / "state"
    state.mkdir()

    try:
        ok, detail = hygiene._stop_over_http(server.server_address[1], "proj", "T-1", state)
    finally:
        server.shutdown()
        server.server_close()

    assert ok is True and detail == "http 200"
