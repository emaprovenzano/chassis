"""Idle engines stop and resume, workers close when their job is done."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pytest
from test_channels_service import Env, until

from chassis.channels.errors import MAX_LIVE_WORKERS, ChannelConflict, ChannelError
from chassis.sessions.constants import CLOSE_IDLE_S, IDLE_STOP_S


class Clock:
    """The manager's clock, moved by hand: no test sleeps for five minutes."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def meta(env: Env, session_id: str) -> dict:
    path = env.registry.runs_dir / f"{session_id}.meta.json"
    return json.loads(path.read_text(encoding="utf-8"))


async def settled(env: Env, session_id: str) -> None:
    live = env.manager.maybe_get(session_id)
    await until(lambda: not live.is_busy() and live.status == "idle")


def test_an_idle_session_stops_its_engine_and_a_message_resumes_the_conversation(
    tmp_path: Path,
) -> None:
    clock = Clock()
    env = Env(tmp_path, clock=clock)

    async def scenario() -> None:
        session = (await env.session("worker"))["run_id"]
        live = env.manager.maybe_get(session)
        await live.send("hello")
        await settled(env, session)
        first = env.fake.sessions[0]

        clock.advance(IDLE_STOP_S - 1)
        await env.manager.stop_idle()
        assert live.is_live() and not first.closed

        clock.advance(2)
        await env.manager.stop_idle()
        assert not live.is_live() and first.closed
        saved = meta(env, session)
        assert (saved["status"], saved["live"], saved["ended_at"]) == ("idle", False, None)
        notices = [
            event.update
            for event in env.registry.events(session)
            if (event.update or {}).get("sessionUpdate") == "notice"
        ]
        assert [(n["severity"], n["title"]) for n in notices] == [("info", "Engine stopped")]

        await env.manager.send(session, "again")
        second = env.fake.sessions[1]
        assert second.config.resume_session_id == live.engine_session_id is not None
        assert live.is_live() and second.sent == ["again"]

    asyncio.run(scenario())


def test_an_idle_orchestrator_stays_live_and_an_idle_worker_stops(tmp_path: Path) -> None:
    clock = Clock()
    env = Env(tmp_path, clock=clock)

    async def scenario() -> None:
        orchestrator = env.manager.maybe_get((await env.session("reasoning"))["run_id"])
        worker = env.manager.maybe_get((await env.session("worker"))["run_id"])
        for live in (orchestrator, worker):
            await live.send("hello")
            await settled(env, live.id)

        clock.advance(IDLE_STOP_S * 3)
        await env.manager.stop_idle()

        assert orchestrator.is_live()
        assert not worker.is_live()

    asyncio.run(scenario())


def test_a_channel_delivery_reopens_a_stopped_session(tmp_path: Path) -> None:
    clock = Clock()
    env = Env(tmp_path, clock=clock)

    async def scenario() -> None:
        sender = (await env.session())["run_id"]
        target = (await env.session("worker"))["run_id"]
        live = env.manager.maybe_get(target)
        await live.send("hello")
        await settled(env, target)
        clock.advance(IDLE_STOP_S + 1)
        await env.manager.stop_idle()
        assert not live.is_live()

        sent = await env.service.send_message(sender, target, "wake up")
        await until(lambda: env.store.get_message(sent["message"]).status == "delivered")
        assert live.is_live()
        assert "wake up" in env.fake.sessions[-1].sent[-1]

    asyncio.run(scenario())


def test_a_running_turn_or_a_pending_approval_is_never_stopped(tmp_path: Path) -> None:
    clock = Clock()
    env = Env(tmp_path, clock=clock)

    async def scenario() -> None:
        running = (await env.session("worker"))["run_id"]
        waiting = (await env.session("worker"))["run_id"]
        busy = env.manager.maybe_get(running)
        asking = env.manager.maybe_get(waiting)
        await busy.send("interrupt me")
        await asking.send("tool")
        await until(lambda: busy.is_busy() and asking.pending_approvals())

        clock.advance(IDLE_STOP_S * 3)
        await env.manager.stop_idle()

        assert busy.is_live() and asking.is_live()
        assert not any(engine.closed for engine in env.fake.sessions)

    asyncio.run(scenario())


def age_log(env: Env, session_id: str, seconds: float) -> None:
    """The log was last written *seconds* ago (what the sidebar and the idle close read)."""
    then = time.time() - seconds
    os.utime(env.registry.runs_dir / f"{session_id}.jsonl", (then, then))


def test_a_session_idle_past_its_limit_is_closed_and_a_running_one_is_not(
    tmp_path: Path,
) -> None:
    """12 h for a reasoning session, 30 min for a worker; same close path as by hand."""
    env = Env(tmp_path)

    async def scenario() -> None:
        old_orch = (await env.session("reasoning"))["run_id"]
        young_orch = (await env.session("reasoning"))["run_id"]
        old_worker = (await env.session("worker"))["run_id"]
        young_worker = (await env.session("worker"))["run_id"]
        running = (await env.session("worker"))["run_id"]
        for session in (old_orch, young_orch, old_worker, young_worker):
            live = env.manager.maybe_get(session)
            await live.send("hello")
            await settled(env, session)
        busy = env.manager.maybe_get(running)
        await busy.send("interrupt me")
        await until(busy.is_busy)

        age_log(env, old_orch, CLOSE_IDLE_S["reasoning"] + 60)
        age_log(env, young_orch, CLOSE_IDLE_S["reasoning"] - 600)
        age_log(env, old_worker, CLOSE_IDLE_S["worker"] + 60)
        age_log(env, young_worker, CLOSE_IDLE_S["worker"] - 60)
        age_log(env, running, CLOSE_IDLE_S["worker"] * 10)
        await env.manager.stop_idle()

        status = {s: meta(env, s)["status"] for s in (old_orch, young_orch, old_worker)}
        assert status[old_orch] == "done" and status[old_worker] == "done"
        assert status[young_orch] != "done"
        assert meta(env, young_worker)["status"] != "done"
        assert meta(env, running)["status"] != "done" and busy.is_live()

    asyncio.run(scenario())


async def open_worker(env: Env, orchestrator: str, text: str = "do the job") -> tuple[str, str]:
    """A worker the orchestrator opened over a channel (the user pressing Invia)."""
    draft = await env.service.send_message(orchestrator, {"new": {"kind": "worker"}}, text)
    confirmed = await env.service.confirm_draft(draft["draft_id"])
    worker = confirmed["to"]
    await settled(env, worker)
    return worker, confirmed["channel"]


def received(env: Env, session_id: str, needle: str) -> list[str]:
    return [text for text in env.manager.maybe_get(session_id)._engine.sent if needle in text]


def test_report_done_reaches_the_opener_and_close_worker_closes_the_worker(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session())["run_id"]
        stranger = (await env.session())["run_id"]
        worker, channel = await open_worker(env, orchestrator)
        live = env.manager.maybe_get(worker)

        done = await env.service.report_done(worker, "STATUS: done\nFILES: a.py")

        await until(lambda: env.store.get_message(done["message"]).status == "delivered")
        report = received(env, orchestrator, "STATUS: done")[0]
        assert report.startswith("[final report from ") and "close_worker" in report
        assert live.done_pending_check and meta(env, worker)["done_pending_check"] is True
        listed = {item["id"]: item for item in env.service.list_sessions(orchestrator)}
        assert listed[worker]["status"] == "done_pending_check"

        # Only the orchestrator that opened the worker can close it.
        with pytest.raises(ChannelConflict):
            await env.service.close_worker(stranger, worker)
        assert live.is_live()

        closed = await env.service.close_worker(orchestrator, worker, "checked")
        assert closed == {"status": "closed", "session": worker}
        assert not live.is_live() and live.status == "done"
        assert env.store.get_channel(channel).status == "closed"
        assert env.fake.sessions[2].closed

    asyncio.run(scenario())


def test_a_message_to_a_worker_that_reported_puts_it_back_to_work(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session())["run_id"]
        worker, channel = await open_worker(env, orchestrator)
        live = env.manager.maybe_get(worker)
        await env.service.report_done(worker, "STATUS: done")
        assert live.done_pending_check

        await env.service.send_message(orchestrator, {"channel": channel}, "also fix b.py")

        await until(lambda: received(env, worker, "also fix b.py"))
        assert not live.done_pending_check and "done_pending_check" not in meta(env, worker)

    asyncio.run(scenario())


def test_a_worker_turn_without_a_report_or_a_question_sends_one_notice(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session())["run_id"]
        worker, _ = await open_worker(env, orchestrator)
        # The first turn (the job message) ended with a plain answer: one notice.
        await until(lambda: received(env, orchestrator, "ended its turn without a final report"))
        notice = received(env, orchestrator, "ended its turn without a final report")
        assert len(notice) == 1 and "Its last message: none" in notice[0]

        # A turn that ends after a report, or after a question, adds none; a plain one adds one.
        live = env.manager.maybe_get(worker)
        engine = live._engine
        await live.send("interrupt me")
        await until(live.is_busy)
        await engine._emit(
            {
                "type": "update",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "I am stuck on X"},
                },
            }
        )
        await env.service.send_message(worker, orchestrator, "which X do you mean?")
        await env.manager.interrupt(worker)
        await settled(env, worker)
        assert len(received(env, orchestrator, "ended its turn without a final report")) == 1

        await live.send("interrupt me")
        await until(live.is_busy)
        await engine._emit(
            {
                "type": "update",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "I am stuck on Y"},
                },
            }
        )
        await env.manager.interrupt(worker)
        await settled(env, worker)
        await until(
            lambda: len(received(env, orchestrator, "ended its turn without a final report")) == 2
        )
        notices = received(env, orchestrator, "ended its turn without a final report")
        assert len(notices) == 2 and notices[1].endswith("Its last message: I am stuck on Y")

        await live.send("interrupt me")
        await until(live.is_busy)
        await env.service.report_done(worker, "STATUS: done")
        await env.manager.interrupt(worker)
        await settled(env, worker)
        assert len(received(env, orchestrator, "ended its turn without a final report")) == 2

    asyncio.run(scenario())


def test_the_fifth_live_worker_from_a_channel_is_refused(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session())["run_id"]
        by_hand = (await env.session("worker"))["run_id"]  # opened from the UI: not counted
        workers = [(await open_worker(env, orchestrator))[0] for _ in range(MAX_LIVE_WORKERS)]
        assert env.manager.maybe_get(by_hand).is_live()

        with pytest.raises(ChannelError, match="4 workers are running: close one with close_work"):
            await env.service.send_message(orchestrator, {"new": {"kind": "worker"}}, "one more")

        await env.service.close_worker(orchestrator, workers[0])
        await open_worker(env, orchestrator, "now there is room")

    asyncio.run(scenario())
