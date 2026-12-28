"""The one probe: what a harness advertises, read from the fake agent."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from chassis.engines import probe as probe_module
from chassis.engines.harnesses import Harness
from chassis.engines.probe import HarnessFacts, probe
from chassis.engines.profiles import opencode as opencode_module
from chassis.engines.profiles.base import ListedModel, ModelListing
from chassis.engines.profiles.claude import ClaudeProfile
from chassis.engines.profiles.opencode import OpenCodeProfile, parse_models

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
FAKE = Harness(id="fake", label="Fake", command=sys.executable, args=(str(FAKE_AGENT),))


@pytest.fixture(autouse=True)
def no_wait_for_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake agent announces no commands unless told to: do not wait for them."""
    monkeypatch.setattr(probe_module, "COMMANDS_WAIT_S", 0)


def run_probe(tmp_path: Path, env: dict[str, str] | None = None, **kwargs: Any) -> HarnessFacts:
    return asyncio.run(probe(FAKE, env or {}, tmp_path / "probe", **kwargs))


def test_an_agent_that_advertises_fork_shows_fork(tmp_path: Path) -> None:
    assert run_probe(tmp_path, {"FAKE_ACP_FORK": "1"}).capabilities.fork is True
    assert run_probe(tmp_path).capabilities.fork is False


def test_the_probe_reads_models_modes_and_the_efforts_of_each_model(tmp_path: Path) -> None:
    facts = run_probe(tmp_path, {"FAKE_ACP_RESUME": "1", "FAKE_ACP_MCP_HTTP": "1"})

    assert facts.models == (("fake-model-1", "Fake One"), ("fake-model-2", "Fake Two"))
    assert facts.efforts == {
        "fake-model-1": ("low", "medium", "high", "default"),
        "fake-model-2": ("low", "medium", "high", "default"),
    }
    assert facts.modes == ("build", "plan")
    assert facts.capabilities.resume and facts.capabilities.mcp_http
    assert (tmp_path / "probe").is_dir()  # a folder of its own, created once


def test_an_agent_without_a_model_option_has_no_models(tmp_path: Path) -> None:
    facts = run_probe(tmp_path, {"FAKE_ACP_NO_MODEL": "1"})

    assert facts.models == () and facts.efforts == {}


def test_facts_survive_the_trip_through_the_child_json(tmp_path: Path) -> None:
    facts = run_probe(tmp_path, {"FAKE_ACP_FORK": "1"})

    assert HarnessFacts.from_dict(facts.as_dict()) == facts
    with_windows = HarnessFacts(
        capabilities=facts.capabilities,
        models=facts.models,
        efforts=facts.efforts,
        context_windows={"fake-model-1": 400_000},
        modes=facts.modes,
    )
    assert HarnessFacts.from_dict(with_windows.as_dict()) == with_windows


def test_the_probe_keeps_the_agents_own_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The commands arrive right after session/new; the skill and the UI command are dropped."""
    monkeypatch.setattr(probe_module, "COMMANDS_WAIT_S", 20)
    facts = run_probe(tmp_path, {"FAKE_ACP_COMMANDS": "1"})

    assert [(command.name, command.hint) for command in facts.commands] == [
        ("review", "<path>"),
        ("compact", None),
    ]
    assert facts.commands[0].description == "Review the changes"
    assert HarnessFacts.from_dict(facts.as_dict()) == facts


def test_an_agent_without_commands_has_none(tmp_path: Path) -> None:
    facts = run_probe(tmp_path)

    assert facts.commands == ()


def test_claudes_own_list_is_used_and_its_efforts_are_not_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """14 ids with labels and efforts from the initialize exchange, no ACP effort loop."""
    log = tmp_path / "fake.log"
    listing = ModelListing(
        models=(
            ListedModel(id="opus", label="Opus 5.5", efforts=("low", "high", "default")),
            ListedModel(
                id="claude-opus-4-8",
                label="Opus 4.8",
                efforts=("low", "default"),
                context_window=200_000,
            ),
        )
    )
    monkeypatch.setattr(ClaudeProfile, "list_models", lambda self, command, env: listing)

    facts = asyncio.run(
        probe(
            Harness(
                id="claude-code",
                label="Claude Code",
                command=sys.executable,
                args=(str(FAKE_AGENT),),
                profile="claude",
            ),
            {"CHASSIS_FAKE_ACP_LOG": str(log)},
            tmp_path / "probe",
        )
    )

    assert facts.models == (("opus", "Opus 5.5"), ("claude-opus-4-8", "Opus 4.8"))
    assert facts.efforts == {
        "opus": ("low", "high", "default"),
        "claude-opus-4-8": ("low", "default"),
    }
    assert facts.context_windows == {"claude-opus-4-8": 200_000}
    methods = [
        json.loads(line).get("recv", {}).get("method")
        for line in log.read_text(encoding="utf-8").splitlines()
    ]
    assert "session/set_config_option" not in methods


def test_opencode_still_lists_its_ids_and_its_efforts_are_asked_in_a_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The richer listing keeps OpenCode's behavior: ids now, efforts from a session."""
    monkeypatch.setattr(opencode_module, "resolve_executable", lambda command: command)
    monkeypatch.setattr(opencode_module, "API_RETRY_S", 0)
    monkeypatch.setattr(
        opencode_module.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 0, stdout="opencode-go/deepseek-v4.1-flash\nanthropic/claude-sonnet-5-5\n"
        ),
    )

    listing = OpenCodeProfile().list_models("opencode", {})

    assert [model.id for model in listing.models] == [
        "opencode-go/deepseek-v4.1-flash",
        "anthropic/claude-sonnet-5-5",
    ]
    assert all(model.efforts is None for model in listing.models)  # a session still says them


def test_opencode_model_ids_are_parsed_and_noise_is_dropped() -> None:

    text = (
        "# a comment\nopencode-go/deepseek-v4.1-flash\n"
        "anthropic/claude-sonnet-5-5   extra columns\n\nnot-a-model\n"
        "opencode-go/deepseek-v4.1-flash\n"
    )

    assert parse_models(text) == ("opencode-go/deepseek-v4.1-flash", "anthropic/claude-sonnet-5-5")
