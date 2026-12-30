"""Restricted sessions: no repo harness config; chassis instructions as a prompt block."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fake_engine import FakeEngine

from chassis import prompts
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.connection import Connection, ConnectionRuntime
from chassis.core import discovery
from chassis.core.config import Settings
from chassis.engines.harnesses import HarnessTable
from chassis.runs.registry import RunRegistry
from chassis.sessions.constants import EXTRACTION, WORKER
from chassis.sessions.errors import ProjectRefusal
from chassis.sessions.launch import EngineLauncher, _strip_frontmatter


def launcher(
    settings: Settings,
    catalog: ConnectionCatalog,
    engine: FakeEngine,
    *,
    trusted: bool,
) -> EngineLauncher:
    entry = SimpleNamespace(trusted=trusted)
    return EngineLauncher(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=settings.root,
        engine=engine,
        meta_dir=settings.meta_dir,
        mcp=None,
        mcp_url=None,
        entry_of=lambda: entry,
    )


def open_worker(engine_launcher: EngineLauncher, settings: Settings, kind: str = WORKER) -> None:
    asyncio.run(
        engine_launcher.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="default",
            cwd=settings.root,
            kind=kind,
        )
    )


def test_a_repo_cannot_replace_the_orchestrator_prompt(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    repo_prompt = settings.meta_dir / "prompts" / "orchestrator.md"
    repo_prompt.parent.mkdir(parents=True)
    repo_prompt.write_text("mine", encoding="utf-8", newline="\n")
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    text = engine_launcher.prompt("orchestrator")

    assert "mine" not in text
    assert text == _strip_frontmatter(prompts.load("orchestrator"))


def test_a_restricted_session_carries_the_flag_and_the_instructions_block(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    open_worker(engine_launcher, settings)

    config = fake_engine.start_calls[-1]
    worktrees = discovery.state_dir_for(meta=settings.meta_dir) / "worktrees"
    assert config.restricted is True
    assert config.instructions_block is not None
    assert str(worktrees) in config.instructions_block


def test_a_trusted_session_is_not_restricted(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=True)

    open_worker(engine_launcher, settings)

    config = fake_engine.start_calls[-1]
    assert config.restricted is False
    assert config.instructions_block is None


def test_a_headless_restricted_session_gets_no_instructions_block(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    open_worker(engine_launcher, settings, EXTRACTION)

    config = fake_engine.start_calls[-1]
    assert config.restricted is True
    assert config.instructions_block is None


def codex() -> tuple[Connection, ConnectionRuntime]:
    return (
        Connection(id="codex", label="Codex", harness="codex"),
        ConnectionRuntime(env={}, secrets=()),
    )


def start_codex(engine_launcher: EngineLauncher, engine: FakeEngine, settings: Settings) -> None:
    connection, runtime = codex()
    asyncio.run(
        engine_launcher.start(
            engine,
            runtime,
            connection=connection,
            model="gpt-5.6-luna",
            permission_mode="default",
            cwd=settings.root,
            kind=WORKER,
            session_id="S-1",
        )
    )


def test_codex_in_a_restricted_project_with_a_codex_folder_is_refused(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    (settings.root / ".codex").mkdir()
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    with pytest.raises(ProjectRefusal) as caught:
        start_codex(engine_launcher, fake_engine, settings)

    assert caught.value.code == "CODEX_RESTRICTED"
    assert caught.value.params == {"project": settings.root.name}
    assert fake_engine.start_calls == []


def test_codex_in_a_restricted_project_without_the_folder_starts(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    start_codex(engine_launcher, fake_engine, settings)

    assert fake_engine.start_calls[-1].restricted is True


def test_codex_in_a_restricted_worktree_still_goes_through_the_generic_refusal(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    """The project root's .codex is found where the agent would edit, as for a generic agent."""
    (settings.root / ".codex").mkdir()
    worktree = settings.root / "worktrees" / "S-1" / "project"
    worktree.mkdir(parents=True)
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    refusal = engine_launcher.refusal(Connection(id="x", label="X", harness="codex"), worktree)

    assert refusal is not None
    assert refusal.code == "AGENT_CONFIG_RESTRICTED"
    assert refusal.params == {
        "project": worktree.name,
        "agent": "Codex",
        "path": ".codex",
    }


def test_codex_without_a_known_project_config_is_still_refused_in_a_restricted_project(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    codex = replace(catalog.harness_table().get("codex"), project_config=())
    custom = ConnectionCatalog(settings.connections_file, harnesses=HarnessTable([codex]))
    engine_launcher = launcher(settings, custom, fake_engine, trusted=False)

    refusal = engine_launcher.refusal(Connection(id="x", label="X", harness="codex"), settings.root)

    assert refusal is not None
    assert refusal.code == "AGENT_RESTRICTED"
    assert refusal.params == {"project": settings.root.name, "agent": "Codex"}


@pytest.mark.parametrize(
    ("harness", "present", "code"),
    [
        ("claude-code", ".claude", None),
        ("opencode", "opencode.json", None),
        ("antigravity", None, "ANTIGRAVITY_RESTRICTED"),
        ("gemini", None, None),
        ("custom-acp", None, "AGENT_RESTRICTED"),
    ],
)
def test_restricted_refusals_of_the_other_agents_stay_as_they_are(
    settings: Settings,
    catalog: ConnectionCatalog,
    fake_engine: FakeEngine,
    harness: str,
    present: str | None,
    code: str | None,
) -> None:
    if present is not None:
        (settings.root / present).mkdir()
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    refusal = engine_launcher.refusal(Connection(id="x", label="X", harness=harness), settings.root)

    assert (refusal.code if refusal is not None else None) == code


def antigravity() -> tuple[Connection, ConnectionRuntime]:
    return (
        Connection(id="antigravity", label="Antigravity", harness="antigravity"),
        ConnectionRuntime(env={}, secrets=()),
    )


def start_antigravity(
    engine_launcher: EngineLauncher, engine: FakeEngine, settings: Settings
) -> None:
    connection, runtime = antigravity()
    asyncio.run(
        engine_launcher.start(
            engine,
            runtime,
            connection=connection,
            model="gemini-3-pro",
            permission_mode="default",
            cwd=settings.root,
            kind=WORKER,
            session_id="S-2",
        )
    )


def test_antigravity_in_a_restricted_project_is_always_refused(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=False)

    with pytest.raises(ProjectRefusal) as caught:
        start_antigravity(engine_launcher, fake_engine, settings)

    assert caught.value.code == "ANTIGRAVITY_RESTRICTED"
    assert caught.value.params == {"project": settings.root.name}
    assert fake_engine.start_calls == []


def test_antigravity_in_a_trusted_project_starts(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    engine_launcher = launcher(settings, catalog, fake_engine, trusted=True)

    start_antigravity(engine_launcher, fake_engine, settings)

    assert fake_engine.start_calls[-1].restricted is False


def test_open_with_auto_in_a_restricted_project_starts_in_default_and_trusted_keeps_auto(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> None:
    restricted = launcher(settings, catalog, fake_engine, trusted=False)
    asyncio.run(
        restricted.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="auto",
            cwd=settings.root,
            kind=WORKER,
        )
    )
    assert fake_engine.start_calls[-1].permission_mode == "default"
    assert fake_engine.start_calls[-1].restricted is True

    trusted = launcher(settings, catalog, fake_engine, trusted=True)
    asyncio.run(
        trusted.open(
            "deepseek",
            model="deepseek-v4-flash",
            permission_mode="auto",
            cwd=settings.root,
            kind=WORKER,
        )
    )
    assert fake_engine.start_calls[-1].permission_mode == "auto"
