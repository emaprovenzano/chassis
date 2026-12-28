"""A channel to an ACP target: a busy OpenCode-style agent gets the message on idle."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

from chassis.channels.service import ChannelService, ChannelStore
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.engines.acp import AcpEngine
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sessions"))
from fake_engine import FakeEngine  # noqa: E402

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
KEY = "fake-acp-key-0123456789"


async def until(predicate, *, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("condition not met")


def connections_toml(log: Path) -> str:
    return f"""
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"

[connections.fake-acp]
label = "Fake ACP"
harness = "custom-acp"
executable = {json.dumps(sys.executable)}
args = [{json.dumps(str(FAKE_AGENT))}]
models = ["fake-model-1", "fake-model-2"]
default_model = "fake-model-1"
env = {{ CHASSIS_FAKE_ACP_LOG = {json.dumps(str(log))} }}
secret = {{ FAKE_ACP_KEY = "FAKE_TEST_KEY" }}
"""


def test_a_busy_acp_target_receives_the_message_when_its_turn_ends(tmp_path: Path) -> None:
    root = tmp_path / "project"
    meta = root / "p-notes"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "demo"\n\n[project]\nid = "test-chan-0001"\n', encoding="utf-8", newline="\n"
    )
    log = tmp_path / "fake-acp.log"
    connections = tmp_path / "connections.toml"
    connections.write_text(connections_toml(log), encoding="utf-8", newline="\n")
    key_file = tmp_path / ".keys"
    key_file.write_text(
        f"export FAKE_TEST_KEY={KEY}\nexport GATEWAY_KEY=secret-value-0123456789\n",
        encoding="utf-8",
        newline="\n",
    )
    settings = Settings(
        root=root,
        meta_dir=meta,
        state_dir=root / ".chassis",
        connections_file=connections,
    )
    catalog = ConnectionCatalog(connections)
    fake = FakeEngine()

    class MixedEngine:
        """The fake for Claude Code (no real npx here), the ACP engine for the fake agent."""

        def __init__(self) -> None:
            self.acp = AcpEngine(catalog.harness_table())

        async def start(self, config):
            engine = fake if config.harness == "claude-code" else self.acp
            return await engine.start(config)

    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=root,
        engine=MixedEngine(),
        meta_dir=meta,
    )
    service = ChannelService(
        store=ChannelStore(settings.state_dir / "channels.sqlite"),
        manager=manager,
        root=root,
        config_file=tmp_path / "config.toml",
    )
    manager.attach_channels(service)

    async def scenario() -> None:
        sender = await manager.create(
            kind="reasoning", connection="deepseek", model="deepseek-v4-flash"
        )
        acp = await manager.create(kind="reasoning", connection="fake-acp", model="fake-model-1")
        acp_live = manager.maybe_get(acp.run_id)
        await acp_live.send("cancel")  # the fake agent works until session/cancel
        await until(acp_live.is_busy)
        # the agent works on the prompt before the message and the cancel come
        await until(lambda: log.exists() and '"session/prompt"' in log.read_text(encoding="utf-8"))
        draft = await service.send_message(sender.run_id, acp.run_id, "the harness message")
        confirmed = await service.confirm_draft(draft["draft_id"])
        message = service.store.get_message(confirmed["message"])
        assert message is not None and message.status == "pending"
        await manager.interrupt(acp.run_id)
        await until(lambda: service.store.get_message(confirmed["message"]).status == "delivered")
        await manager.close(acp.run_id)
        await manager.close(sender.run_id)

    asyncio.run(scenario())

    frames = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    prompts = [
        frame
        for frame in frames
        if isinstance(frame.get("recv"), dict) and frame["recv"].get("method") == "session/prompt"
    ]
    texts = [
        block.get("text", "")
        for frame in prompts
        for block in (frame["recv"].get("params") or {}).get("prompt") or []
        if isinstance(block, dict)
    ]
    assert any(text.startswith("[message from the lead ") for text in texts)
    assert any("the harness message" in text for text in texts)
