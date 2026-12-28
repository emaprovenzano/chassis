"""The channel/checkpoint tools on the shared registry."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from chassis.channels.service import ChannelService, ChannelStore
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager
from chassis.tools.registry import (
    CHANNEL_TOOLS,
    CHECKPOINT_TOOLS,
    TITLE_TOOLS,
    WORKER_TOOLS,
    Tools,
    memory_context,
    merge,
    tools_for,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sessions"))
from fake_engine import FakeEngine  # noqa: E402

CONNECTIONS = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"
efforts = { "deepseek-v4-flash" = ["low", "medium", "high"] }
"""

MODEL = "deepseek-v4-flash"


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "project"
        self.meta = self.root / "demo-notes"
        self.meta.mkdir(parents=True)
        (self.meta / "chassis.toml").write_text(
            'name = "demo"\n\n[project]\nid = "test-chan-0004"\n', encoding="utf-8", newline="\n"
        )
        connections = tmp_path / "connections.toml"
        connections.write_text(CONNECTIONS, encoding="utf-8", newline="\n")
        key_file = tmp_path / ".keys"
        key_file.write_text(
            "export GATEWAY_KEY=secret-value-0123456789\n", encoding="utf-8", newline="\n"
        )
        catalog = ConnectionCatalog(connections)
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
            catalog=catalog,
            cwd=self.root,
            engine=self.fake,
            meta_dir=self.meta,
        )
        self.service = ChannelService(
            store=ChannelStore(settings.state_dir / "channels.sqlite"),
            manager=self.manager,
            root=self.root,
            config_file=tmp_path / "config.toml",
        )
        self.manager.attach_channels(self.service)

    async def session(self, kind: str = "reasoning") -> str:
        summary = await self.manager.create(kind=kind, connection="deepseek", model=MODEL)
        return summary.run_id


def test_the_shared_registry_lists_the_tools_by_kind(tmp_path: Path) -> None:
    env = Env(tmp_path)
    worker_ctx = memory_context(env.meta, root=env.root, session_id="S-1", kind="worker")
    worker_ctx = merge(worker_ctx, channels=env.service, gates=object())
    names = set(tools_for(worker_ctx))
    assert names >= CHANNEL_TOOLS
    assert "list_connections" in names
    assert names >= CHECKPOINT_TOOLS
    assert names >= WORKER_TOOLS
    assert "mem_write" not in names
    assert not TITLE_TOOLS & names

    reasoning_ctx = memory_context(env.meta, root=env.root, session_id="S-2", kind="reasoning")
    reasoning_ctx = merge(reasoning_ctx, channels=env.service)
    names = set(tools_for(reasoning_ctx))
    assert names >= CHANNEL_TOOLS
    assert names >= TITLE_TOOLS
    assert "list_connections" in names
    assert not CHECKPOINT_TOOLS & names


def test_list_connections_through_the_registry(tmp_path: Path) -> None:
    """The agent reads the ids of the connections it may delegate to."""
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        outcome = await Tools(ctx).list_connections()

        assert outcome.is_error is False
        assert outcome.payload["yours"] == "deepseek"
        connection = next(
            item for item in outcome.payload["connections"] if item["id"] == "deepseek"
        )
        assert connection["id"] == "deepseek"
        assert connection["default_model"] == MODEL
        assert connection["models"][0]["id"] == MODEL
        assert connection["refused_here"] is None

    asyncio.run(scenario())


def test_list_sessions_and_send_message_through_the_registry(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        target = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        tools = Tools(ctx)
        listing = await tools.list_sessions()
        assert listing.is_error is False
        assert [item["id"] for item in listing.payload] == [target]
        assert listing.payload[0]["busy"] is False

        # A reasoning session is another conversation of the user: the first message is a draft.
        draft = await tools.send_message({"session": target}, "please look")
        assert draft.is_error is False
        assert draft.payload["status"] == "draft"
        assert draft.payload["draft_id"].startswith("cd-")

        unknown = await tools.close_channel("ch-nope")
        assert unknown.is_error is True
        assert "unknown channel" in unknown.payload["error"]

    asyncio.run(scenario())


def test_set_title_through_the_registry(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        tools = Tools(ctx)

        outcome = await tools.set_title("A short title")
        assert outcome.is_error is False
        assert outcome.payload == {"status": "ok", "title": "A short title"}
        assert env.manager.get(sender).title == "A short title"

        empty = await tools.set_title("   ")
        assert empty.is_error is True
        assert "a title needs some text" in empty.payload["error"]

    asyncio.run(scenario())


def test_a_first_message_to_an_existing_worker_opens_the_channel_without_a_draft(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        worker = await env.session("worker")
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        sent = await Tools(ctx).send_message({"session": worker}, "start the job")
        assert sent.is_error is False
        assert sent.payload["status"] != "draft"
        channel = env.service.store.channel_between(sender, worker)
        assert channel is not None and channel.opened_by == sender

    asyncio.run(scenario())


def _drafts(env: Env) -> list[object]:
    return list(env.service.store._all("SELECT id FROM channel_messages WHERE status = 'draft'"))


def test_a_new_target_with_a_wrong_connection_is_refused_before_any_draft(
    tmp_path: Path,
) -> None:
    """The draft is checked when it is made, and the agent gets the valid ids."""
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        outcome = await Tools(ctx).send_message({"new": {"connection": "Antigravity"}}, "go")

        assert outcome.is_error is True
        assert "unknown connection: Antigravity" in outcome.payload["error"]
        assert "use one of these ids:" in outcome.payload["error"]
        assert "deepseek" in outcome.payload["error"]
        assert _drafts(env) == []

    asyncio.run(scenario())


def test_a_new_target_with_an_unknown_model_is_refused_before_any_draft(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        outcome = await Tools(ctx).send_message(
            {"new": {"connection": "deepseek", "model": "Gemini 4 Neon"}}, "go"
        )

        assert outcome.is_error is True
        assert "use one of these ids: deepseek-v4-flash" in outcome.payload["error"]
        assert _drafts(env) == []

    asyncio.run(scenario())


def test_a_new_target_with_an_effort_the_model_lacks_is_refused_before_any_draft(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        outcome = await Tools(ctx).send_message(
            {"new": {"connection": "deepseek", "model": MODEL, "effort": "xhigh"}}, "go"
        )

        assert outcome.is_error is True
        assert "use one of: low, medium, high" in outcome.payload["error"]
        assert _drafts(env) == []

    asyncio.run(scenario())


def test_a_valid_new_target_still_opens_a_draft(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        sender = await env.session()
        ctx = merge(
            memory_context(env.meta, root=env.root, session_id=sender, kind="reasoning"),
            channels=env.service,
        )
        draft = await Tools(ctx).send_message(
            {"new": {"connection": "deepseek", "model": MODEL, "effort": "high"}}, "do it"
        )

        assert draft.is_error is False
        assert draft.payload["status"] == "draft"
        assert len(_drafts(env)) == 1

    asyncio.run(scenario())
