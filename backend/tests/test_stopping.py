"""The controlled stop: check, drain, cancel, extract within a limit, pending."""

from __future__ import annotations

import asyncio
import functools
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from chassis.appsettings.router import router
from chassis.commands.server import StopGate
from chassis.events.broker import EventsBroker
from chassis.extraction.service import Outcome
from chassis.sessions.stopping import Stopper


def aio(test: Any) -> Any:
    """Run an ``async def`` test in its own loop (no async plugin is installed)."""

    @functools.wraps(test)
    def run() -> None:
        asyncio.run(test())

    return run


class FakeSession:
    def __init__(self, session_id: str, busy: bool = False, ends_after: float = 0.0) -> None:
        self.id, self.title, self.busy = session_id, "Title " + session_id, busy
        self.ends_after = ends_after  # > 0: the cancel is slow, the turn ends on its own later

    def is_busy(self) -> bool:
        return self.busy

    async def interrupt(self) -> None:
        if self.ends_after:
            asyncio.get_running_loop().call_later(self.ends_after, setattr, self, "busy", False)
        else:
            self.busy = False


class FakeService:
    def __init__(
        self, candidates: list[str], slow: set[str] | None = None, fail=(), status=None
    ) -> None:
        self.candidates, self.slow, self.fail = candidates, slow or set(), set(fail)
        self.status = status or {}  # session id -> outcome status; "boom" raises
        self.extracted: list[str] = []
        self.saved: list[str] | None = None

    def stop_candidates(self) -> list[str]:
        return list(self.candidates)

    async def extract(self, session_id: str, reason: str) -> Outcome:
        assert reason == "stop"
        if session_id in self.slow:
            await asyncio.sleep(30)
        if self.status.get(session_id) == "boom":
            raise RuntimeError("boom")
        self.extracted.append(session_id)
        if session_id in self.status:
            return Outcome(self.status[session_id])
        return Outcome("failed" if session_id in self.fail else "done")

    def save_pending(self, ids: list[str]) -> None:
        self.saved = ids


async def _noop() -> None:
    return None


def world(
    sessions: list[FakeSession], service: FakeService, limit: float = 60.0, built: bool = True
):
    manager = SimpleNamespace(live_sessions=lambda: sessions, shutdown=_noop)
    state = SimpleNamespace(session_manager=manager, extraction=service)
    runtime = SimpleNamespace(entry=SimpleNamespace(name="proj"), app=SimpleNamespace(state=state))
    hub = SimpleNamespace(
        runtimes=lambda: [runtime] if built else [], runtimes_with_runs=lambda: [runtime]
    )
    broker = EventsBroker(lambda: {})
    flags = {"drain": False, "exit": False}
    stopper = Stopper(
        hub,  # type: ignore[arg-type]
        broker,
        drain=lambda: flags.__setitem__("drain", True),
        exit_now=lambda: flags.__setitem__("exit", True),
        limit_s=limit,
    )
    return stopper, flags, broker


@aio
async def test_stop_with_nothing_working_extracts_and_exits() -> None:
    service = FakeService(["a", "b"])
    stopper, flags, broker = world([FakeSession("a")], service)
    assert stopper.working() == []
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert service.extracted == ["a", "b"] and service.saved == []
    assert flags == {"drain": True, "exit": True}
    assert broker._stop_state["phase"] == "closing"
    assert broker._stop_state["total"] == 2


@aio
async def test_working_sessions_are_listed_and_cancelled_before_the_extraction() -> None:
    session = FakeSession("a", busy=True)
    service = FakeService(["a"])
    stopper, flags, _ = world([session], service)
    assert stopper.working() == [{"id": "a", "title": "Title a", "project": "proj"}]
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert session.busy is False and service.extracted == ["a"] and flags["exit"]


@aio
async def test_the_limit_writes_the_rest_to_the_pending_list() -> None:
    service = FakeService(["a", "slow", "c"], slow={"slow"})
    stopper, flags, _ = world([], service, limit=0.2)
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert service.extracted == ["a"]
    assert service.saved == ["slow", "c"] and flags["exit"]


@aio
async def test_a_failed_extraction_goes_to_the_pending_list() -> None:
    service = FakeService(["a", "b"], fail={"a"})
    stopper, _, _ = world([], service)
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert service.saved == ["a"]


def test_a_signal_only_writes_the_pending_list() -> None:
    service = FakeService(["a", "b"])
    stopper, flags, _ = world([], service)
    stopper.write_pending()
    assert service.saved == ["a", "b"] and service.extracted == [] and not flags["exit"]


@aio
async def test_the_broker_sends_the_stopping_state() -> None:
    broker = EventsBroker(lambda: {}, interval_s=0.01, wake_s=0.01)
    got: list[str] = []

    async def read() -> None:
        async for chunk in broker.subscribe(lambda: False):
            if chunk.startswith("event: stopping"):
                got.append(chunk)
                return

    task = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    broker.set_stop_state({"phase": "extracting", "done": 1, "total": 3})
    await asyncio.wait_for(task, 2)
    assert json.loads(got[0].split("data: ", 1)[1]) == {
        "phase": "extracting",
        "done": 1,
        "total": 3,
    }


async def _call(gate: StopGate, method: str, path: str) -> int:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def ok(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})

    gate.app = ok
    await gate({"type": "http", "method": method, "path": path}, receive, send)
    return sent[0]["status"]


@aio
async def test_draining_refuses_writes_but_not_reads_or_the_server_routes() -> None:
    gate = StopGate(None)  # type: ignore[arg-type]
    gate.draining = True
    assert await _call(gate, "POST", "/api/p/x/api/sessions/s/messages") == 503
    assert await _call(gate, "POST", "/api/p/x/api/sessions/s/approvals/a") == 503
    assert await _call(gate, "GET", "/api/p/x/api/runs") == 200
    assert await _call(gate, "POST", "/api/server/shutdown") == 200


def _client(stopper: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.stopper = stopper
    app.state.app_settings = SimpleNamespace(state_dir="/st")
    return TestClient(app)


def test_shutdown_is_refused_with_the_list_unless_forced(tmp_path: Path) -> None:
    started: list[bool] = []
    found = [{"id": "a", "title": "T", "project": "p"}]
    stopper = SimpleNamespace(working=lambda: found, begin=lambda: started.append(True), state=None)
    client = _client(stopper)
    response = client.post("/api/server/shutdown")
    assert response.status_code == 409 and response.json()["sessions"] == found
    assert started == []
    assert client.get("/api/server/working").json() == {
        "sessions": found,
        "stopping": None,
        "state_dir": str(Path("/st")),
    }
    assert client.post("/api/server/shutdown?force=true").status_code == 202
    assert started == [True]
    stopper.working = lambda: []  # type: ignore[attr-defined]
    assert client.post("/api/server/shutdown").status_code == 202


def test_the_start_resumes_only_the_projects_with_a_pending_list(
    monkeypatch: Any, tmp_path: Path
) -> None:
    from chassis.projects import hub as hub_mod
    from chassis.projects.hub import Hub

    with_list, without = tmp_path / "a", tmp_path / "b"
    for state in (with_list, without):
        state.mkdir()
    (with_list / "extraction-pending.json").write_text('{"sessions": ["S-1"]}', encoding="utf-8")
    resumed: list[str] = []

    class Service:
        def __init__(self, name: str) -> None:
            self.name = name

        async def run_pending(self) -> None:
            resumed.append(self.name)

    entries = [
        SimpleNamespace(id="a", path=with_list, is_available=lambda: True),
        SimpleNamespace(id="b", path=without, is_available=lambda: True),
    ]
    monkeypatch.setattr(
        hub_mod,
        "Settings",
        SimpleNamespace(of=lambda _app, project: SimpleNamespace(state_dir=project.root)),
    )
    monkeypatch.setattr(hub_mod, "ProjectContext", lambda path: SimpleNamespace(root=path))
    hub = Hub.__new__(Hub)
    hub.registry = SimpleNamespace(list=lambda: entries)  # type: ignore[assignment]
    hub.app_settings = None  # type: ignore[assignment]
    hub.runtime = lambda ident: SimpleNamespace(  # type: ignore[method-assign]
        app=SimpleNamespace(state=SimpleNamespace(extraction=Service(ident)))
    )

    asyncio.run(hub.resume_extractions())

    assert resumed == ["a"]


@aio
async def test_a_turn_that_ends_during_the_cancel_wait_is_extracted() -> None:
    session = FakeSession("a", busy=True, ends_after=0.3)
    service = FakeService(["a"])
    stopper, flags, _ = world([session], service)
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert session.busy is False and service.extracted == ["a"] and service.saved == []
    assert flags["exit"]


@aio
async def test_a_stop_right_after_start_sees_projects_whose_runtime_was_never_built() -> None:
    service = FakeService(["a"])
    stopper, _, _ = world([], service, built=False)  # only runtimes_with_runs() has it
    stopper.begin()
    await stopper._task  # type: ignore[misc]
    assert service.extracted == ["a"]


def test_every_outcome_is_logged_and_only_settled_ones_leave_the_pending_list(
    caplog: Any,
) -> None:
    import logging

    caplog.set_level(logging.INFO)
    service = FakeService(
        ["done", "small", "unfinished", "boom"],
        status={"small": "skipped:too small", "unfinished": "skipped:unfinished", "boom": "boom"},
    )
    stopper, _, _ = world([], service)

    async def go() -> None:
        stopper.begin()
        await stopper._task  # type: ignore[misc]

    asyncio.run(go())
    assert service.saved == ["unfinished", "boom"]
    text = "\n".join(r.getMessage() for r in caplog.records)
    for outcome in ("done", "skipped:too small", "skipped:unfinished", "error"):
        assert outcome in text
    assert any(r.exc_info for r in caplog.records)  # the exception comes with its traceback


@aio
async def test_the_event_streams_end_before_the_exit() -> None:
    broker = EventsBroker(lambda: {}, interval_s=0.01, wake_s=5.0)
    ended = asyncio.Event()

    async def read() -> None:
        async for _ in broker.subscribe(lambda: False):
            pass
        ended.set()

    task = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    broker.close()
    await asyncio.wait_for(ended.wait(), 1)
    await task
