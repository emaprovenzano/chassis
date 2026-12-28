"""Live DeepSeek session through the real Claude Agent SDK.

Skipped unless ``CHASSIS_LIVE=1``; it consumes the user's DeepSeek credits.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.engines.acp import AcpEngine
from chassis.engines.harnesses import load_harnesses
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("CHASSIS_LIVE") != "1",
        reason="set CHASSIS_LIVE=1 to run live connection tests",
    ),
]


def test_deepseek_session_answers_pong(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path)
    catalog = ConnectionCatalog()
    info = next(item for item in catalog.list() if item.id == "deepseek")
    if not info.available:
        pytest.skip(info.reason or "deepseek is not configured")

    registry = RunRegistry(settings.runs_dir)
    manager = SessionManager(
        registry=registry,
        catalog=catalog,
        cwd=tmp_path,
        engine=AcpEngine(load_harnesses()),
    )

    async def scenario() -> None:
        summary = await manager.create("deepseek", title="live")
        try:
            await manager.send(summary.run_id, "reply with the word PONG")
            loop = asyncio.get_running_loop()
            deadline = loop.time() + 180
            result = None
            while loop.time() < deadline:
                await asyncio.sleep(0.5)
                parsed, _, _ = await asyncio.to_thread(registry.snapshot, summary.run_id, 500)
                result = next((event for event in reversed(parsed) if event.kind == "result"), None)
                if result is not None:
                    break
        finally:
            await manager.close(summary.run_id)

        assert result is not None, "no result event from the deepseek session"
        assert result.is_error is False
        assert result.text is not None
        assert "PONG" in result.text.upper()

    asyncio.run(scenario())
