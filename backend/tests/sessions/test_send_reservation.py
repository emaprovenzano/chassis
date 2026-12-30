"""A turn is reserved before any await, and released when the files cannot be prepared."""

from __future__ import annotations

import asyncio

import pytest
from fake_engine import FakeEngine

from chassis.attachments.schemas import AttachmentInfo
from chassis.attachments.service import AttachmentNotFound, Attachments
from chassis.core.config import Settings
from chassis.sessions.errors import TurnInProgress
from chassis.sessions.manager import SessionManager


def draft(manager: SessionManager, name: str, body: bytes = b"data") -> AttachmentInfo:
    upload = manager._attachments.begin(name)
    upload.write(body)
    return upload.finish()


async def until_idle(session: object, timeout: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while session.is_busy() and asyncio.get_running_loop().time() < deadline:  # type: ignore[attr-defined]
        await asyncio.sleep(0.01)


def test_two_sends_together_without_attachments_only_one_starts(
    manager: SessionManager, fake_engine: FakeEngine
) -> None:
    async def scenario() -> None:
        summary = await manager.create(connection="deepseek", model="deepseek-v4-flash")
        results = await asyncio.gather(
            manager.send(summary.run_id, "one"),
            manager.send(summary.run_id, "two"),
            return_exceptions=True,
        )
        errors = [item for item in results if isinstance(item, BaseException)]
        assert len(errors) == 1
        assert isinstance(errors[0], TurnInProgress)
        session = manager.get(summary.run_id)
        assert session._turns_sent == 1
        await until_idle(session)
        lines = (manager.runs_dir / f"{summary.run_id}.jsonl").read_text(encoding="utf-8")
        assert lines.count("user_message_chunk") == 1
        assert fake_engine.sessions[0].sent == ["one"]

    asyncio.run(scenario())


def test_two_sends_together_with_attachments_only_one_starts(
    manager: SessionManager, settings: Settings, fake_engine: FakeEngine
) -> None:
    info = draft(manager, "note.txt")

    async def scenario() -> None:
        summary = await manager.create(connection="deepseek", model="deepseek-v4-flash")
        results = await asyncio.gather(
            manager.send(summary.run_id, "one", [info.id]),
            manager.send(summary.run_id, "two", [info.id]),
            return_exceptions=True,
        )
        errors = [item for item in results if isinstance(item, BaseException)]
        assert len(errors) == 1
        assert isinstance(errors[0], TurnInProgress)
        await until_idle(manager.get(summary.run_id))
        assert fake_engine.sessions[0].sent == ["one"]
        assert (settings.runs_dir / f"{summary.run_id}.files" / info.id / "note.txt").is_file()
        assert not (settings.state_dir / "attachments" / info.id).exists()

    asyncio.run(scenario())


def test_a_copy_error_releases_the_turn_and_keeps_the_draft(
    manager: SessionManager,
    settings: Settings,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = draft(manager, "report.pdf", b"%PDF")
    original = Attachments.link
    broken = {"yes": True}
    observed: list[bool] = []
    live: dict[str, object] = {}

    def flaky(self: Attachments, run_id: str, infos: list[AttachmentInfo]) -> list[object]:
        if broken["yes"]:
            observed.append(bool(live[run_id]._turn_running))  # type: ignore[attr-defined]
            raise OSError("copy failed")
        return original(self, run_id, infos)

    monkeypatch.setattr(Attachments, "link", flaky)

    async def scenario() -> None:
        summary = await manager.create(connection="deepseek", model="deepseek-v4-flash")
        session = manager.get(summary.run_id)
        live[summary.run_id] = session
        with pytest.raises(OSError, match="copy failed"):
            await manager.send(summary.run_id, "with file", [info.id])
        assert observed == [True]
        assert session.is_busy() is False
        assert session.status == "idle"
        assert session._turn_running is False
        assert session._turns_sent == 0
        assert fake_engine.sessions[0].sent == []
        log_path = manager.runs_dir / f"{summary.run_id}.jsonl"
        log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        assert "user_message_chunk" not in log
        assert (settings.state_dir / "attachments" / info.id / "report.pdf").exists()

        broken["yes"] = False
        await manager.send(summary.run_id, "ok")
        await until_idle(session)
        assert fake_engine.sessions[0].sent == ["ok"]
        assert session.is_busy() is False and session.status == "idle"

        await manager.send(summary.run_id, "with file", [info.id])
        await until_idle(session)
        assert fake_engine.sessions[0].sent == ["ok", "with file"]
        assert (settings.runs_dir / f"{summary.run_id}.files" / info.id / "report.pdf").is_file()
        assert not (settings.state_dir / "attachments" / info.id).exists()

    asyncio.run(scenario())


def test_an_unknown_attachment_after_reservation_releases_the_turn(
    manager: SessionManager, fake_engine: FakeEngine
) -> None:
    async def scenario() -> None:
        summary = await manager.create(connection="deepseek", model="deepseek-v4-flash")
        session = manager.get(summary.run_id)
        with pytest.raises(AttachmentNotFound):
            await session.send("hi", ["att-0000000000000000"])
        assert session.is_busy() is False
        assert session.status == "idle"
        assert session._turn_running is False
        assert session._turns_sent == 0
        await manager.send(summary.run_id, "ok")
        await until_idle(session)
        assert fake_engine.sessions[0].sent == ["ok"]

    asyncio.run(scenario())
