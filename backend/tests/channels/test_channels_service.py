"""Channels end to end on the manager: drafts, Invia, pending, delivery, controls, guard."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chassis import instructions
from chassis.channels.service import ChannelConflict, ChannelError, ChannelService, ChannelStore
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import userdirs
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sessions"))
from fake_engine import FakeEngine  # noqa: E402

CONNECTIONS = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
endpoint = "https://api.deepseek.com/anthropic"
secret = { ANTHROPIC_AUTH_TOKEN = "GATEWAY_KEY" }
"""

MODEL = "deepseek-v4-flash"


class Env:
    def __init__(
        self,
        tmp_path: Path,
        limit: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.root = tmp_path / "project"
        self.meta = self.root / "demo-notes"
        self.meta.mkdir(parents=True)
        (self.meta / "chassis.toml").write_text(
            'name = "demo"\n\n[project]\nid = "test-chan-0003"\n', encoding="utf-8", newline="\n"
        )
        if limit is not None:
            userdirs.set_loop_limit(tmp_path / "config.toml", limit)
        connections = tmp_path / "connections.toml"
        connections.write_text(CONNECTIONS, encoding="utf-8", newline="\n")
        key_file = tmp_path / ".keys"
        key_file.write_text(
            "export GATEWAY_KEY=secret-value-0123456789\n", encoding="utf-8", newline="\n"
        )
        self.catalog = ConnectionCatalog(connections)
        self.fake = FakeEngine()
        settings = Settings(
            root=self.root,
            meta_dir=self.meta,
            state_dir=self.root / ".chassis",
            connections_file=connections,
        )
        self.registry = RunRegistry(settings.runs_dir)
        self.manager = SessionManager(
            registry=self.registry,
            catalog=self.catalog,
            cwd=self.root,
            engine=self.fake,
            meta_dir=self.meta,
            clock=clock,
        )
        self.store = ChannelStore(settings.state_dir / "channels.sqlite")
        self.service = ChannelService(
            store=self.store,
            manager=self.manager,
            root=self.root,
            config_file=tmp_path / "config.toml",
        )
        self.manager.attach_channels(self.service)

    async def session(self, kind: str = "reasoning", **extra: Any) -> dict[str, Any]:
        summary = await self.manager.create(kind=kind, connection="deepseek", model=MODEL, **extra)
        return summary.model_dump()


async def until(predicate, *, timeout: float = 4.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condition not met")


def events(env: Env, session_id: str) -> list[Any]:
    return env.registry.events(session_id)


def channel_events(env: Env, session_id: str, kind: str | None = None) -> list[dict]:
    return [
        event.channel
        for event in events(env, session_id)
        if event.type == "channel"
        and event.channel is not None
        and (kind is None or event.channel.get("kind") == kind)
    ]


def test_a_draft_becomes_a_channel_and_a_busy_target_delivers_on_idle(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        live = env.manager.maybe_get(target["run_id"])
        await live.send("interrupt me")
        await until(live.is_busy)

        answer = await env.service.send_message(
            sender["run_id"], target["run_id"], "please review the diff"
        )
        assert answer["status"] == "draft"
        draft_id = answer["draft_id"]
        assert answer["text"] == "please review the diff"
        assert channel_events(env, sender["run_id"], "draft")

        confirmed = await env.service.confirm_draft(draft_id)
        message_id = confirmed["message"]
        message = env.store.get_message(message_id)
        assert message is not None and message.status == "pending"
        assert confirmed["status"] == "pending"
        # Both threads have the same card, still pending.
        assert channel_events(env, sender["run_id"], "message")[-1]["status"] == "pending"
        assert channel_events(env, target["run_id"], "message")[-1]["status"] == "pending"

        await env.manager.interrupt(target["run_id"])
        await until(lambda: env.store.get_message(message_id).status == "delivered")
        assert channel_events(env, target["run_id"], "message")[-1]["status"] == "delivered"
        # The injected turn carries the header and did not add a plain "You" chunk.
        injected = live._engine.sent[-1]
        assert injected.startswith(
            f"[message from the lead {sender['run_id']} · channel {confirmed['channel']}]"
        )
        assert "please review the diff" in injected
        assert not [
            event
            for event in events(env, target["run_id"])
            if event.type == "update"
            and (event.update or {}).get("sessionUpdate") == "user_message_chunk"
            and "channel" in ((event.update or {}).get("content") or {}).get("text", "")
        ]

    asyncio.run(scenario())


def test_send_now_interrupts_the_target(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        live = env.manager.maybe_get(target["run_id"])
        await live.send("interrupt me")
        await until(live.is_busy)
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "urgent")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        message_id = confirmed["message"]
        assert env.store.get_message(message_id).status == "pending"
        result = await env.service.send_now(message_id)
        assert result["status"] == "delivered"
        assert live._engine.interrupted is True

    asyncio.run(scenario())


def test_edit_and_drop_a_pending_message(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        live = env.manager.maybe_get(target["run_id"])
        await live.send("interrupt me")
        await until(live.is_busy)
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "first")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        message_id = confirmed["message"]

        env.service.edit(message_id, "first, edited")
        assert env.store.get_message(message_id).text == "first, edited"
        assert channel_events(env, target["run_id"], "message")[-1]["text"] == "first, edited"

        env.service.drop(message_id)
        assert env.store.get_message(message_id).status == "dropped"
        assert channel_events(env, target["run_id"], "message")[-1]["status"] == "dropped"

    asyncio.run(scenario())


def test_the_loop_guard_pauses_after_the_limit_and_a_user_action_resets_it(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path, limit=2)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "one")
        first = await env.service.confirm_draft(draft["draft_id"])
        await until(lambda: env.store.get_message(first["message"]).status == "delivered")
        await until(lambda: not env.manager.get(target["run_id"]).is_busy())

        second = await env.service.send_message(sender["run_id"], target["run_id"], "two")
        assert second["status"] in ("pending", "delivered")
        await until(
            lambda: env.store.get_channel(first["channel"]).status == "paused",
            timeout=6,
        )
        channel = env.store.get_channel(first["channel"])
        assert channel is not None and channel.auto_messages >= 2
        states = [
            item
            for item in channel_events(env, target["run_id"], "state")
            if item.get("status") == "paused"
        ]
        assert states and "loop guard" in (states[-1].get("reason") or "")

        await env.service.resume(first["channel"])
        assert env.store.get_channel(first["channel"]).auto_messages == 0
        assert env.store.get_channel(first["channel"]).status == "open"

        # Pause, edit and drop are user actions too: they reset the counter.
        env.store.touch(first["channel"], auto_messages=1)
        await env.service.pause(first["channel"])
        assert env.store.get_channel(first["channel"]).auto_messages == 0
        await env.service.resume(first["channel"])

    asyncio.run(scenario())


def test_orchestrator_to_orchestrator_on_an_open_channel(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        first = await env.session()
        second = await env.session()
        draft = await env.service.send_message(first["run_id"], second["run_id"], "hello")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        await until(lambda: env.store.get_message(confirmed["message"]).status == "delivered")
        await until(lambda: not env.manager.get(second["run_id"]).is_busy())

        reply = await env.service.send_message(second["run_id"], first["run_id"], "hi back")
        assert reply["status"] in ("pending", "delivered")
        assert reply["channel"] == confirmed["channel"]
        assert channel_events(env, second["run_id"], "draft") == []

    asyncio.run(scenario())


def test_a_closed_session_is_never_a_target(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        await env.manager.close(target["run_id"])
        with pytest.raises(ChannelConflict, match="closed"):
            await env.service.send_message(sender["run_id"], target["run_id"], "hello")

    asyncio.run(scenario())


def test_closing_a_member_closes_the_channel_and_keeps_dropped_messages(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        live = env.manager.maybe_get(target["run_id"])
        await live.send("interrupt me")
        await until(live.is_busy)
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "waiting")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        await env.manager.close(target["run_id"])
        channel = env.store.get_channel(confirmed["channel"])
        assert channel is not None and channel.status == "closed"
        assert env.store.get_message(confirmed["message"]).status == "dropped"
        assert any(
            item.get("status") == "closed"
            for item in channel_events(env, sender["run_id"], "state")
        )
        assert channel_events(env, sender["run_id"], "message")[-1]["status"] == "dropped"

    asyncio.run(scenario())


def prepare_worker_project(env: Env) -> None:
    repo = env.root / "proj-be"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)
    specs = env.meta / "specs"
    specs.mkdir()
    (specs / "S-00001.md").write_text(
        "# S-00001 — do it\n\n- Repos: proj-be\n- Branch: feature/S-00001-do-it\n",
        encoding="utf-8",
        newline="\n",
    )


def test_set_title_names_the_session_and_cleans_it(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session = await env.session(kind="reasoning")

        result = await env.service.set_title(session["run_id"], "  First line\nsecond\tline  ")
        assert result == {"status": "ok", "title": "First line second line"}
        live = env.manager.get(session["run_id"])
        assert live.title == "First line second line"
        assert live.title_by_user is False

        cut = await env.service.set_title(session["run_id"], "a" * 70)
        assert cut == {"status": "ok", "title": "a" * 59 + "…"}
        assert len(cut["title"]) == 60

        with pytest.raises(ChannelError, match="a title needs some text"):
            await env.service.set_title(session["run_id"], "  \n ")
        with pytest.raises(ChannelError, match="a title needs some text"):
            await env.service.set_title(session["run_id"], 123)

    asyncio.run(scenario())


def test_set_title_keeps_a_user_title(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session = await env.session(kind="reasoning")
        await env.manager.rename(session["run_id"], "User title")

        result = await env.service.set_title(session["run_id"], "Agent name")

        assert result == {
            "status": "kept",
            "title": "User title",
            "reason": "the user named this session",
        }
        assert env.manager.get(session["run_id"]).title == "User title"

    asyncio.run(scenario())


def test_set_title_refuses_a_closed_session(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        with pytest.raises(ChannelConflict, match="this session is not open any more"):
            await env.service.set_title("S-not-open", "A title")

    asyncio.run(scenario())


def test_a_new_target_picks_its_kind_connection_model_and_effort(tmp_path: Path) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {
                "new": {
                    "kind": "worker",
                    "connection": "deepseek",
                    "model": MODEL,
                    "effort": "high",
                }
            },
            "Implement S-00001 please",
        )
        confirmed = await env.service.confirm_draft(answer["draft_id"])
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None and worker.kind == "worker"
        summary = await worker.summary()
        assert summary.connection == "deepseek" and summary.model == MODEL
        assert worker.config_options == {"effort": "high"}
        assert len(worker._engine.sent) == 1
        assert env.store.get_message(confirmed["message"]).status == "delivered"

    asyncio.run(scenario())


def test_a_provider_key_is_ignored_and_the_senders_connection_is_used(tmp_path: Path) -> None:
    """The old key is gone; a target naming only ``provider`` inherits the sender."""
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {"new": {"kind": "worker", "provider": "Antigravity"}},
            "Implement S-00001 please",
        )
        confirmed = await env.service.confirm_draft(answer["draft_id"])
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert (summary.connection, summary.model) == (sender["connection"], sender["model"])

    asyncio.run(scenario())


def test_a_new_target_without_a_model_runs_on_the_sender_models(tmp_path: Path) -> None:
    """No default model; an unspecified target inherits the sender's connection/model."""
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {"new": {"kind": "worker"}},
            "Implement S-00001 please",
        )
        confirmed = await env.service.confirm_draft(answer["draft_id"])
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert (summary.connection, summary.model) == (sender["connection"], sender["model"])

    asyncio.run(scenario())


def test_a_worker_made_with_a_title_has_it(tmp_path: Path) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {
                "new": {
                    "kind": "worker",
                    "title": "  Item search\nfor export  ",
                    "connection": "deepseek",
                    "model": MODEL,
                }
            },
            "Implement the whole feature please",
        )
        confirmed = await env.service.confirm_draft(answer["draft_id"])
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert summary.title == "Item search for export"
        assert summary.title_by_user is None

    asyncio.run(scenario())


def test_a_worker_without_a_title_takes_the_first_line(tmp_path: Path) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {"new": {"kind": "worker", "connection": "deepseek", "model": MODEL}},
            "Implement S-00001 please\nwith all the details",
        )
        confirmed = await env.service.confirm_draft(answer["draft_id"])
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert summary.title == "Implement S-00001 please"

    asyncio.run(scenario())


def test_confirming_with_the_cards_target_keeps_the_stored_title(tmp_path: Path) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {
                "new": {
                    "kind": "worker",
                    "title": "Feature title",
                    "connection": "deepseek",
                    "model": MODEL,
                }
            },
            "Implement the whole feature please",
        )
        confirmed = await env.service.confirm_draft(
            answer["draft_id"],
            target={
                "new": {
                    "kind": "worker",
                    "connection": "deepseek",
                    "model": MODEL,
                    "effort": "high",
                }
            },
        )
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert summary.title == "Feature title"

    asyncio.run(scenario())


def test_a_new_target_title_must_be_text(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        for bad in ("", "   ", 123):
            with pytest.raises(ChannelError, match="the new session's title must be text"):
                await env.service.send_message(
                    sender["run_id"], {"new": {"kind": "worker", "title": bad}}, "go"
                )

    asyncio.run(scenario())


def test_a_preset_target_is_refused_with_a_clear_error(tmp_path: Path) -> None:
    """Presets were removed: an old caller must get the message, not a crash."""
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        with pytest.raises(ChannelError, match="presets are no longer supported"):
            await env.service.send_message(
                sender["run_id"], {"new": {"preset": "second"}}, "look at this"
            )

    asyncio.run(scenario())


def test_the_loop_limit_is_read_from_the_global_config(tmp_path: Path) -> None:
    """The limit lives in ``config.toml``; a project's own table is not read."""
    env = Env(tmp_path, limit=5)
    (env.meta / "chassis.toml").write_text(
        'name = "demo"\n\n[project]\nid = "test-chan-0003"\n\n[channels]\nloop_limit = 9\n',
        encoding="utf-8",
        newline="\n",
    )

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "x")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        payload = next(
            item for item in env.service.channels() if item["id"] == confirmed["channel"]
        )
        assert payload["loop_limit"] == 5

    asyncio.run(scenario())


def test_the_injected_header_names_the_sender_by_role_not_by_its_title(tmp_path: Path) -> None:
    """A title is user text and never goes in the header of a delivered message."""
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session(title="count the files")
        target = await env.session()
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "the task")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        message = env.store.get_message(confirmed["message"])
        channel = env.store.get_channel(confirmed["channel"])
        assert message is not None and channel is not None
        text = env.service._injected_text(message, channel)
        assert text.startswith(f"[message from the lead {sender['run_id']} · channel {channel.id}]")
        assert "count the files" not in text.splitlines()[0]

    asyncio.run(scenario())


def test_the_injected_header_calls_a_worker_a_worker(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        worker = await env.session(kind="worker", title="count the files")
        target = await env.session()
        draft = await env.service.send_message(worker["run_id"], target["run_id"], "done")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        message = env.store.get_message(confirmed["message"])
        channel = env.store.get_channel(confirmed["channel"])
        assert message is not None and channel is not None
        text = env.service._injected_text(message, channel)
        assert text.startswith(f"[message from the worker {worker['run_id']} ·")

    asyncio.run(scenario())


def test_a_paused_channel_tells_the_agent_to_stop_and_wait(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        draft = await env.service.send_message(sender["run_id"], target["run_id"], "one")
        confirmed = await env.service.confirm_draft(draft["draft_id"])
        await until(lambda: env.store.get_message(confirmed["message"]).status == "delivered")
        await env.service.pause(confirmed["channel"])
        with pytest.raises(ChannelConflict) as caught:
            await env.service.send_message(sender["run_id"], target["run_id"], "two")
        text = str(caught.value)
        assert "paused by the user" in text
        assert "stop and wait" in text
        assert "do not retry" in text

    asyncio.run(scenario())


def test_a_worker_draft_with_a_spec_is_refused_when_the_worktree_is_missing(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)

    async def scenario() -> None:
        sender = await env.session()
        with pytest.raises(ChannelError, match="create the worktree of S-00001 before delegating"):
            await env.service.send_message(
                sender["run_id"],
                {
                    "new": {
                        "kind": "worker",
                        "spec": "S-00001",
                        "connection": "deepseek",
                        "model": MODEL,
                    }
                },
                "Implement S-00001",
            )

    asyncio.run(scenario())


def test_a_worker_draft_with_a_spec_starts_in_its_worktree_titled_by_the_heading(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)
    prepare_worker_project(env)
    repo = env.root / "proj-be"
    worktree = instructions.worktrees_dir(env.root, env.meta) / "S-00001-short" / "proj-be"
    worktree.parent.mkdir(parents=True)
    subprocess.run(
        ["git", "worktree", "add", "-q", "-b", "feature/S-00001-do-it", str(worktree)],
        cwd=repo,
        check=True,
    )

    async def scenario() -> None:
        sender = await env.session()
        answer = await env.service.send_message(
            sender["run_id"],
            {
                "new": {
                    "kind": "worker",
                    "spec": "S-00001",
                    "title": "Ignored title",
                    "connection": "deepseek",
                    "model": MODEL,
                }
            },
            "Implement S-00001",
        )
        confirmed = await env.service.confirm_draft(
            answer["draft_id"],
            target={
                "new": {
                    "kind": "worker",
                    "connection": "deepseek",
                    "model": MODEL,
                    "effort": "high",
                }
            },
        )
        worker = env.manager.maybe_get(confirmed["to"])
        assert worker is not None
        summary = await worker.summary()
        assert summary.title == "S-00001 — do it"
        assert summary.cwd == str(worktree.resolve())
        assert summary.spec == str((env.meta / "specs" / "S-00001.md").resolve())

    asyncio.run(scenario())


def test_a_worker_cannot_close_a_channel_another_session_opened(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        lead = await env.session()
        worker = await env.session("worker")
        channel = env.store.create_channel(
            "ch-1", lead["run_id"], worker["run_id"], opened_by=lead["run_id"]
        )

        with pytest.raises(ChannelConflict) as caught:
            await env.service.close_channel_tool(worker["run_id"], channel.id)

        assert str(caught.value) == (
            "only the session that opened this channel can close it: "
            "use report_done when your work is finished"
        )
        assert env.store.get_channel(channel.id).status == "open"

        closed = await env.service.close_channel_tool(lead["run_id"], channel.id)
        assert closed == {"status": "closed", "channel": channel.id}

    asyncio.run(scenario())


def test_a_draft_proposes_the_senders_own_agent_and_model(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        draft = await env.service.send_message(
            sender["run_id"],
            {"new": {"kind": "worker", "title": "x"}},
            "Implement it",
        )

        assert draft["target"] == {
            "new": {
                "kind": "worker",
                "title": "x",
                "connection": sender["connection"],
                "model": sender["model"],
            }
        }

        explicit = await env.service.send_message(
            sender["run_id"],
            {
                "new": {
                    "kind": "worker",
                    "title": "y",
                    "connection": sender["connection"],
                    "model": sender["model"],
                }
            },
            "Implement it too",
        )

        assert explicit["target"] == {
            "new": {
                "kind": "worker",
                "title": "y",
                "connection": sender["connection"],
                "model": sender["model"],
            }
        }

    asyncio.run(scenario())
