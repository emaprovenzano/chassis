"""The question in the session meta and summary, clearing and the needs-you state."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from test_channels_service import Env, until

from chassis.attachments.service import AttachmentNotFound, Attachments
from chassis.runs.activity import needs_you
from chassis.sessions.hygiene import _row_state
from chassis.sessions.manager import SessionManager
from chassis.tools.registry import Tools, memory_context, merge


def context(env: Env, session_id: str, kind: str = "reasoning") -> Any:
    return merge(
        memory_context(env.meta, root=env.root, session_id=session_id, kind=kind),
        channels=env.service,
    )


def question(text: str = "Which colour should I use?") -> dict[str, Any]:
    return {
        "question": text,
        "header": "Colour",
        "options": [
            {"label": "Blue", "description": "Calm"},
            {"label": "Amber"},
        ],
    }


def meta(env: Env, session_id: str) -> dict[str, Any]:
    path = env.registry.runs_dir / f"{session_id}.meta.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_question_is_in_the_summary_and_survives_a_restart(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        outcome = await Tools(context(env, session_id)).ask_user([question()])
        assert outcome.is_error is False

        summary = env.manager.maybe_summary(session_id)
        assert summary is not None and summary.question is not None
        assert summary.question.questions[0].question == "Which colour should I use?"
        assert meta(env, session_id)["question"]["questions"][0]["header"] == "Colour"

        # A second server process: the restored session keeps the question with no engine.
        restarted = SessionManager(
            registry=env.registry,
            catalog=env.catalog,
            cwd=env.root,
            engine=env.fake,
            meta_dir=env.meta,
        )
        restored = restarted.get(session_id)
        assert restored.is_live() is False
        assert restored.question is not None
        assert restored.question.id == summary.question.id
        restored_summary = restarted.maybe_summary(session_id)
        assert restored_summary is not None and restored_summary.question is not None
        assert restored_summary.question.questions[0].header == "Colour"

    asyncio.run(scenario())


def test_a_user_message_clears_the_question_and_logs_only_counts(
    tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.core import logs

    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        caplog.set_level(logs.AI_SUPP, logger="chassis")
        logs.configure("ai_supp")
        try:
            await Tools(context(env, session_id)).ask_user(
                [question("A private question"), question("Another private question")]
            )
            assert env.manager.maybe_summary(session_id).question is not None
            await env.manager.send(session_id, "Blue")
        finally:
            logs.configure("info")
        await until(lambda: not env.manager.get(session_id).is_busy())

        summary = env.manager.maybe_summary(session_id)
        assert summary is not None and summary.question is None
        assert meta(env, session_id)["question"] is None
        records = [
            record
            for record in caplog.records
            if record.__dict__.get("event") in ("question.asked", "question.answered")
        ]
        events = [record.__dict__.get("event") for record in records]
        assert events == ["question.asked", "question.answered"]
        assert all(record.__dict__.get("session") == session_id for record in records)
        assert "questions=2" in records[0].getMessage()
        assert "questions=2" in records[1].getMessage()
        messages = " ".join(record.getMessage() for record in records)
        assert "private question" not in messages
        assert "Blue" not in messages

    asyncio.run(scenario())


def test_a_channel_message_leaves_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await Tools(context(env, session_id)).ask_user([question()])
        await env.manager.deliver(session_id, "a message from a channel")
        await until(lambda: not env.manager.get(session_id).is_busy())
        assert env.manager.maybe_summary(session_id).question is not None

    asyncio.run(scenario())


def test_a_failed_send_leaves_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await Tools(context(env, session_id)).ask_user([question()])

        with pytest.raises(AttachmentNotFound):
            await env.manager.send(session_id, "with a missing file", ["att-0000000000000000"])
        assert env.manager.maybe_summary(session_id).question is not None

        upload = env.manager._attachments.begin("note.txt")
        upload.write(b"data")
        info = upload.finish()
        original = Attachments.link

        def broken(self: Attachments, run_id: str, infos: list[Any]) -> list[Any]:
            raise OSError("copy failed")

        Attachments.link = broken  # type: ignore[method-assign]
        try:
            with pytest.raises(OSError, match="copy failed"):
                await env.manager.send(session_id, "with a file", [info.id])
        finally:
            Attachments.link = original  # type: ignore[method-assign]
        live = env.manager.get(session_id)
        assert live.is_busy() is False
        assert env.manager.maybe_summary(session_id).question is not None

    asyncio.run(scenario())


def test_an_engine_send_failure_leaves_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await Tools(context(env, session_id)).ask_user([question()])
        engine = env.fake.sessions[-1]

        async def fail(text: str, attachments: Any = ()) -> None:
            raise RuntimeError("engine refused")

        engine.send = fail  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="engine refused"):
            await env.manager.send(session_id, "Blue")
        assert env.manager.maybe_summary(session_id).question is not None

    asyncio.run(scenario())


def test_closing_the_session_clears_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await Tools(context(env, session_id)).ask_user([question()])
        await env.manager.close(session_id)
        summary = env.manager.maybe_summary(session_id)
        assert summary is not None and summary.question is None
        assert meta(env, session_id)["question"] is None

    asyncio.run(scenario())


def test_a_second_call_replaces_the_question_in_the_summary(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        tools = Tools(context(env, session_id))
        await tools.ask_user([question("First?")])
        first = env.manager.maybe_summary(session_id).question
        assert first is not None
        await tools.ask_user([question("Second?")])
        second = env.manager.maybe_summary(session_id).question
        assert second is not None
        assert second.id != first.id
        assert second.questions[0].question == "Second?"

    asyncio.run(scenario())


def test_a_fork_starts_without_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await env.manager.send(session_id, "hello")
        await until(lambda: not env.manager.get(session_id).is_busy())
        await until(lambda: env.manager.get(session_id).engine_session_id is not None)
        await Tools(context(env, session_id)).ask_user([question()])
        assert env.manager.maybe_summary(session_id).question is not None
        fork = await env.manager.fork(session_id)
        assert fork.question is None
        assert env.manager.maybe_summary(fork.run_id).question is None

    asyncio.run(scenario())


def test_a_question_marks_the_run_as_waiting_for_the_user(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = (await env.session("reasoning"))["run_id"]
        await Tools(context(env, session_id)).ask_user([question()])
        summary = env.manager.maybe_summary(session_id)
        assert summary is not None
        assert needs_you(summary) is True
        assert _row_state(summary, 1000.0, None) == "waiting"

        running = summary.model_copy(update={"status": "running", "effective_status": "running"})
        assert needs_you(running) is False
        assert _row_state(running, 1000.0, 1000.0) == "running"

        idle = summary.model_copy(update={"question": None})
        assert needs_you(idle) is False
        assert _row_state(idle, 1000.0, None) == "idle"

    asyncio.run(scenario())
