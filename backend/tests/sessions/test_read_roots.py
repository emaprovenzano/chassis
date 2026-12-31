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


def test_the_sessions_own_files_folder_is_a_read_root_for_every_kind(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine)
    files = engine_launcher.session_files_dir("S-1")

    assert engine_launcher.read_roots(REASONING, "S-1") == (
        discovery.state_dir_for(meta=settings.meta_dir) / "worktrees",
        files,
    )
    assert engine_launcher.read_roots(WORKER, "S-1") == (files,)
    assert engine_launcher.read_roots(REASONING) == (
        discovery.state_dir_for(meta=settings.meta_dir) / "worktrees",
    )


def test_the_session_roots_name_only_its_own_files_folder(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine)

    roots = engine_launcher.session_roots("S-1")

    assert engine_launcher.session_files_dir("S-1") in roots
    assert engine_launcher.session_files_dir("S-2") not in roots
    assert engine_launcher.session_files_dir("S-1") not in engine_launcher.session_roots()


def test_claude_and_opencode_read_only_the_own_sessions_files_for_lead_and_worker(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    import json
    import os

    from chassis.core.pathutil import claude_absolute
    from chassis.engines.profiles import opencode_policy as policy
    from chassis.engines.profiles.claude import permission_rules
    from chassis.engines.profiles.opencode import OpenCodeProfile

    engine_launcher = launcher(settings, catalog, fake_engine)
    own = engine_launcher.session_files_dir("S-1")
    other = engine_launcher.session_files_dir("S-2")
    for kind in (REASONING, WORKER):
        asyncio.run(
            engine_launcher.open(
                "deepseek",
                model="deepseek-v4-flash",
                permission_mode="default",
                cwd=settings.root,
                kind=kind,
                session_id="S-1",
            )
        )
        config = fake_engine.start_calls[-1]
        assert own in config.read_roots
        assert own in config.own_roots
        assert other not in config.read_roots and other not in config.own_roots

        # Claude: an allow Read rule for this session's folder only.
        allow = permission_rules(config).get("allow", [])
        assert f"Read({claude_absolute(Path(os.path.realpath(own)))}/**)" in allow
        assert f"Read({claude_absolute(Path(os.path.realpath(other)))}/**)" not in allow

        # OpenCode: external_directory allows this session's folder only.
        env = OpenCodeProfile().environment(config, {})
        document = json.loads(env[policy.ENV_VAR])
        external = document["permission"]["external_directory"]
        assert external[f"{own}/**"] == "allow"
        assert f"{other}/**" not in external
        assert external["*"] == "ask"


def test_a_headless_config_gets_no_session_roots(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine)
    asyncio.run(
        engine_launcher.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="default",
            cwd=settings.root,
            kind=EXTRACTION,
            session_id="S-1",
        )
    )
    config = fake_engine.start_calls[-1]
    assert config.read_roots == ()
    assert config.own_roots == ()
