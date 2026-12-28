"""A failed agent start names the agent and the log has the text."""

from __future__ import annotations

import asyncio

import pytest
from fake_engine import FakeEngine

from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.constants import REASONING
from chassis.sessions.errors import EngineStartFailed
from chassis.sessions.launch import EngineLauncher


def test_a_failed_engine_start_raises_a_coded_error_with_the_connection_label(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    fake_engine.start_error = RuntimeError("session/new: no answer within 60s")
    engine_launcher = EngineLauncher(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=fake_engine,
        meta_dir=settings.meta_dir,
        mcp=None,
        mcp_url=None,
    )

    with pytest.raises(EngineStartFailed) as info:
        asyncio.run(
            engine_launcher.open(
                "deepseek",
                model="deepseek-v4-flash",
                permission_mode="default",
                cwd=settings.root,
                kind=REASONING,
            )
        )

    assert info.value.code == "engine_start_failed"
    assert info.value.params == {"connection": "DeepSeek"}


def test_a_failed_start_forgets_the_token_it_issued(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    from types import SimpleNamespace

    fake_engine.start_error = RuntimeError("session/new: no answer within 60s")
    forgotten: list[str] = []
    engine_launcher = EngineLauncher(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=fake_engine,
        meta_dir=settings.meta_dir,
        mcp=SimpleNamespace(
            register=lambda _ctx: "token", forget=lambda _sid: forgotten.append(_sid)
        ),
        mcp_url="http://127.0.0.1:8765/mcp/",
    )
    http_server = {
        "type": "http",
        "url": "http://127.0.0.1:8765/mcp/",
        "headers": {"Authorization": "Bearer token"},
    }
    engine_launcher.mcp_http_server = lambda *_a, **_k: http_server  # type: ignore[method-assign]

    with pytest.raises(EngineStartFailed):
        asyncio.run(
            engine_launcher.open(
                "deepseek",
                model="deepseek-v4-flash",
                permission_mode="default",
                cwd=settings.root,
                kind=REASONING,
                session_id="S-1",
            )
        )

    assert forgotten == ["S-1"]
