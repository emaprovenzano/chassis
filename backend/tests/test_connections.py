"""Unit tests for connection profiles and spawn-time key resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.connections.catalog import ConnectionCatalog, capabilities_of
from chassis.connections.connection import UnknownConnection
from chassis.engines.probe import HarnessFacts
from chassis.engines.profiles import pick_profile
from chassis.engines.profiles.antigravity import AntigravityProfile
from chassis.engines.profiles.claude import ClaudeProfile
from chassis.engines.profiles.codex import CodexProfile
from chassis.engines.profiles.generic import GenericProfile
from chassis.engines.profiles.opencode import OpenCodeProfile


def test_capabilities_carry_the_permission_modes_the_agent_really_has() -> None:
    """The UI offers only the modes the agent's own ids map to."""
    expected = ["default", "auto"]
    assert (
        capabilities_of(
            HarnessFacts(modes=("build", "plan")), pick_profile("opencode")
        ).permission_modes
        == expected
    )
    assert (
        capabilities_of(
            HarnessFacts(modes=("read-only", "workspace-write", "agent", "agent-full-access")),
            pick_profile(None),
        ).permission_modes
        == expected
    )
    assert capabilities_of(
        HarnessFacts(modes=("default", "acceptEdits", "plan")),
        pick_profile("claude"),
    ).permission_modes == ["default", "acceptEdits", "auto"]


def test_capabilities_say_whether_automatic_uses_the_agents_reviewer() -> None:
    claude = ("default", "acceptEdits", "plan", "auto")
    codex = ("read-only", "workspace-write", "agent", "agent-full-access")

    assert capabilities_of(HarnessFacts(modes=claude), ClaudeProfile()).auto_review is True
    assert (
        capabilities_of(HarnessFacts(modes=claude), ClaudeProfile(), isolated=True).auto_review
        is False
    )
    assert capabilities_of(HarnessFacts(modes=codex), CodexProfile()).auto_review is True
    for profile, modes in (
        (OpenCodeProfile(), ("build", "plan")),
        (AntigravityProfile(), ("default", "accept-edits", "auto")),
        (GenericProfile(), codex),
    ):
        assert capabilities_of(HarnessFacts(modes=modes), profile).auto_review is False
    assert capabilities_of(None, ClaudeProfile()).auto_review is False


def test_builtin_profiles_are_available_without_secrets(tmp_path: Path) -> None:
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    # Opening a list never asks the agent: the start check does.
    catalog.refresh_models()
    infos = {info.id: info for info in catalog.list()}

    # The list is whatever Claude Code reports (faked in conftest), with its names
    assert infos["claude-pro"].models == [
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    ]
    labels = infos["claude-pro"].model_labels
    assert labels["claude-opus-5-5"] == "Opus 5.5"
    # A connection has no default model any more, the user picks one every session
    assert infos["claude-pro"].default_model is None
    assert infos["claude-pro"].default_effort is None
    assert infos["claude-pro"].harness == "claude-code"
    assert infos["claude-pro"].harness_label == "Claude Code"
    assert infos["claude-pro"].available is True
    assert infos["claude-pro"].reason is None


def test_the_usage_source_is_a_property_of_the_harness(tmp_path: Path) -> None:
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    table = catalog.harness_table()

    assert table.get("claude-code").usage == "claude-limits"
    assert table.get("opencode").usage == "opencode-stats"
    assert table.get("codex").usage == ""


def test_only_claude_is_configured_by_default(tmp_path: Path) -> None:
    """Everything else, the built-in OpenCode profile included, needs adding."""
    catalog = ConnectionCatalog(tmp_path / "none.toml")

    assert [item.id for item in catalog.list()] == ["claude-pro"]
    assert catalog.get("opencode").id == "opencode"
    with pytest.raises(UnknownConnection):
        catalog.get("deepseek")


def test_a_connection_is_listed_once_signalled_enabled(tmp_path: Path) -> None:
    connections = tmp_path / "connections.toml"
    connections.write_text(
        '[connections.opencode]\nharness = "opencode"\ncommand = "true"\nenabled = true\n',
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(connections)

    assert [item.id for item in catalog.list()] == ["claude-pro", "opencode"]


def old_secrets_profile(tmp_path: Path) -> Path:
    """A connection table of the old shape (``secrets`` naming a key-file variable)."""
    table = tmp_path / "connections.toml"
    table.write_text(
        """
[connections.ds-file]
label = "DeepSeek"
harness = "claude-code"
models = ["deepseek-v4-flash"]
endpoint = "https://api.deepseek.com/anthropic"
secret = { ANTHROPIC_AUTH_TOKEN = "GATEWAY_KEY" }
""",
        encoding="utf-8",
        newline="\n",
    )
    return table


def test_a_secrets_table_loads_and_the_connection_is_not_configured(tmp_path: Path) -> None:
    catalog = ConnectionCatalog(old_secrets_profile(tmp_path))

    connection = catalog.get("ds-file")

    assert connection.secret == {}
    assert catalog.is_configured(connection) is False
    assert connection.id not in [item.id for item in catalog.list()]
    assert catalog.info(connection).secret_source is None


def test_a_keyring_profile_keeps_the_key_out_of_the_env(tmp_path: Path) -> None:
    """The key goes to Claude Code through ``apiKeyHelper``, never through the env."""
    from chassis.connections import keyring_store

    table = tmp_path / "connections.toml"
    table.write_text(
        """
[connections.ds-keyring]
label = "DeepSeek"
harness = "claude-code"
models = ["deepseek-v4-flash"]
enabled = true
endpoint = "https://api.deepseek.com/anthropic"
[connections.ds-keyring.secret]
keyring = "ds-keyring"
""",
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(table)
    profile = catalog.get("ds-keyring")

    keyring_store.set("ds-keyring", "secret-value-1")
    runtime = catalog.runtime(profile)
    assert runtime.env == {}
    assert profile.endpoint == "https://api.deepseek.com/anthropic"
    assert runtime.secrets == ()
    assert catalog.info(profile).secret_source == "keyring"
    helper = catalog.api_key_helper(profile)
    assert helper is not None and "-P -m chassis key-helper ds-keyring" in helper
    assert "secret-value-1" not in helper
    assert catalog.secret_value("ds-keyring") == "secret-value-1"


def test_connections_file_overrides_builtins(tmp_path: Path) -> None:
    connections = tmp_path / "connections.toml"
    connections.write_text(
        """
[connections.deepseek]
label = "DeepSeek custom"
models = ["deepseek-v4-flash", "other-model"]
default_model = "other-model"
endpoint = "http://localhost:9999"

[connections.local]
label = "Local"
harness = "claude-code"
models = ["m1"]
default_model = "m1"
default_effort = "low"
""",
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(connections)

    # `default_model` is the user's default for new sessions
    deepseek = catalog.get("deepseek")
    assert deepseek.label == "DeepSeek custom"
    assert deepseek.models == ("deepseek-v4-flash", "other-model")
    assert deepseek.default_model == "other-model"
    assert deepseek.default_effort is None
    # No built-in profile to inherit from any more: the table is the whole profile.
    assert catalog.get("local").label == "Local"


def test_unknown_connection_raises(tmp_path: Path) -> None:
    catalog = ConnectionCatalog(tmp_path / "none.toml")

    with pytest.raises(UnknownConnection):
        catalog.get("does-not-exist")


def test_a_subscription_saved_before_the_probe_keeps_its_effort_levels(tmp_path: Path) -> None:
    """Claude-pro with no stored levels shows the documented ones, not "default"."""
    table = tmp_path / "connections.toml"
    table.write_text(
        """
[connections.claude-pro]
label = "Claude Pro"
harness = "claude-code"
models = ["sonnet"]
enabled = true
""",
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(table)
    info = catalog.info(catalog.get("claude-pro"))
    assert info.efforts == {"sonnet": ["low", "medium", "high", "xhigh", "max"]}


def test_claude_efforts_come_from_the_probe_when_none_are_saved(tmp_path: Path) -> None:
    """The built-in claude-pro has no saved models or levels; the probed ones show."""
    from chassis.connections.facts import FactsCache
    from facts_helpers import facts_answer

    answer = facts_answer(
        [("default", "Default"), ("haiku", "Haiku")],
        efforts={"default": ["low", "high", "default"]},
    )
    catalog = ConnectionCatalog(
        tmp_path / "connections.toml", facts=FactsCache(runner=lambda request: answer)
    )
    connection = catalog.get("claude-pro")
    catalog.discover(connection)
    info = catalog.info(connection)
    # The harness's own "default" effort and "default" model are never offered.
    assert info.efforts == {"default": ["low", "high"]}
    assert info.models == ["haiku"]
    assert info.available_models == ["haiku"]
