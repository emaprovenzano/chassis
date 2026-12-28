"""The missing-report notice says why a worker stopped; system notices are lines."""

from __future__ import annotations

import asyncio
from pathlib import Path

from test_channels_service import Env, channel_events, until


def _channel(env: Env, orchestrator: str, worker: str) -> str:
    channel = env.store.create_channel("ch-1", orchestrator, worker, orchestrator)
    return channel.id


def test_the_notice_names_the_denied_command_and_the_cancellation(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session("reasoning"))["run_id"]
        worker = (await env.session("worker"))["run_id"]
        channel_id = _channel(env, orchestrator, worker)
        live = env.manager.maybe_get(worker)
        live.last_denied = "git push"
        live.last_stop_reason = "cancelled"
        live.last_text = ""
        title = env.service._title(worker)
        await env.service._note_missing_report(live)
        message = env.store.messages_for(channel_id)[-1]
        assert message.kind == "system"
        assert message.text == (
            f"worker {title} stopped without a report: you denied git push "
            "and its agent cancelled the turn. Its last message: none"
        )

    asyncio.run(scenario())


def test_the_notice_names_the_denial_without_a_cancellation(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session("reasoning"))["run_id"]
        worker = (await env.session("worker"))["run_id"]
        channel_id = _channel(env, orchestrator, worker)
        live = env.manager.maybe_get(worker)
        live.last_denied = "/tmp/app.py"
        live.last_stop_reason = "end_turn"
        live.last_text = "I could not write"
        title = env.service._title(worker)
        await env.service._note_missing_report(live)
        message = env.store.messages_for(channel_id)[-1]
        assert message.text == (
            f"worker {title} stopped without a report: you denied /tmp/app.py. "
            "Its last message: I could not write"
        )

    asyncio.run(scenario())


def test_the_notice_says_when_the_turn_was_cancelled(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session("reasoning"))["run_id"]
        worker = (await env.session("worker"))["run_id"]
        channel_id = _channel(env, orchestrator, worker)
        live = env.manager.maybe_get(worker)
        live.last_stop_reason = "cancelled"
        live.last_text = "almost done"
        title = env.service._title(worker)
        await env.service._note_missing_report(live)
        message = env.store.messages_for(channel_id)[-1]
        assert message.text == (
            f"worker {title} stopped without a report: its turn was cancelled. "
            "Its last message: almost done"
        )

    asyncio.run(scenario())


def test_the_plain_notice_keeps_its_sentence(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session("reasoning"))["run_id"]
        worker = (await env.session("worker"))["run_id"]
        channel_id = _channel(env, orchestrator, worker)
        live = env.manager.maybe_get(worker)
        live.last_stop_reason = "end_turn"
        live.last_text = ""
        title = env.service._title(worker)
        await env.service._note_missing_report(live)
        message = env.store.messages_for(channel_id)[-1]
        assert message.text == (
            f"worker {title} ended its turn without a final report. Its last message: none"
        )

    asyncio.run(scenario())


def test_last_denied_is_reset_at_the_next_turn(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        worker = (await env.session("worker"))["run_id"]
        live = env.manager.maybe_get(worker)
        live.last_denied = "git push"
        live.last_stop_reason = "cancelled"
        await live.send("hello")
        await until(lambda: not live.is_busy())
        assert live.last_denied is None
        assert live.last_stop_reason == "end_turn"

    asyncio.run(scenario())


def test_emit_message_keeps_the_system_kind_and_the_member_kinds(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        orchestrator = (await env.session("reasoning"))["run_id"]
        worker = (await env.session("worker"))["run_id"]
        channel_id = _channel(env, orchestrator, worker)
        message = env.store.add_message(
            channel_id=channel_id,
            from_session=worker,
            to_session=orchestrator,
            kind="system",
            text="worker stopped",
            status="pending",
        )
        env.service._emit_message(message)
        for session_id in (orchestrator, worker):
            payload = channel_events(env, session_id, "system")[-1]
            assert payload["kind"] == "system"
            assert payload["from_kind"] == "worker"
            assert payload["to_kind"] == "reasoning"

    asyncio.run(scenario())


def test_a_draft_payload_carries_the_member_kinds(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = (await env.session("reasoning"))["run_id"]
        draft = await env.service.send_message(sender, {"new": {"kind": "worker"}}, "do the job")
        payload = channel_events(env, sender, "draft")[-1]
        assert payload["from_kind"] == "reasoning"
        assert payload["to_kind"] == "worker"
        assert draft["draft_id"]

    asyncio.run(scenario())


def test_a_denied_approval_records_last_denied_on_the_session(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        worker = (await env.session("worker"))["run_id"]
        live = env.manager.maybe_get(worker)
        await live.send("tool")
        await until(lambda: bool(live.pending_approvals()))
        approval = live.pending_approvals()[0]
        await live.resolve_approval(approval.approval_id, "deny", None)
        assert live.last_denied == "ls -la"

    asyncio.run(scenario())
