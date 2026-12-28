"""Reading the project's worktrees from a reasoning session."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fake_engine import FakeEngine

from chassis.connections.catalog import ConnectionCatalog
from chassis.core import discovery
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.constants import EXTRACTION, REASONING, WORKER
from chassis.sessions.launch import EngineLauncher


def launcher(settings: Settings, catalog: ConnectionCatalog, engine: FakeEngine) -> EngineLauncher:
    return EngineLauncher(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=engine,
        meta_dir=settings.meta_dir,
        mcp=None,
        mcp_url=None,
    )


def test_a_reasoning_session_reads_the_project_worktrees(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    roots = launcher(settings, catalog, fake_engine).read_roots(REASONING)

    assert roots == (discovery.state_dir_for(meta=settings.meta_dir) / "worktrees",)


def test_a_worker_session_gets_no_read_roots(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    assert launcher(settings, catalog, fake_engine).read_roots(WORKER) == ()


def test_the_session_config_carries_them_and_headless_has_none(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine)

    asyncio.run(
        engine_launcher.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="default",
            cwd=settings.root,
            kind=REASONING,
        )
    )
    assert fake_engine.start_calls[-1].read_roots == (
        discovery.state_dir_for(meta=settings.meta_dir) / "worktrees",
    )

    asyncio.run(
        engine_launcher.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="default",
            cwd=settings.root,
            kind=EXTRACTION,
        )
    )
    assert fake_engine.start_calls[-1].read_roots == ()


def test_no_meta_dir_means_no_read_roots(
    tmp_path: Path, settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    bare = EngineLauncher(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=tmp_path,
        engine=fake_engine,
        meta_dir=None,
        mcp=None,
        mcp_url=None,
    )

    assert bare.read_roots(REASONING) == ()
