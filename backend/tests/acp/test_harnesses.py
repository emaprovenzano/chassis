"""The packaged harness table."""

from __future__ import annotations

from pathlib import Path

import pytest

import chassis.engines.harnesses as harnesses_module
from chassis.engines.base import EngineConfig
from chassis.engines.harnesses import load_harnesses
from chassis.engines.profiles import pick_profile
from chassis.engines.profiles.antigravity import AntigravityProfile


def test_the_packaged_table_lists_the_harnesses() -> None:
    table = load_harnesses()
    ids = [harness.id for harness in table.list()]

    assert len(ids) == 12
    assert ids[:4] == ["opencode", "claude-code", "codex", "gemini"]
    assert ids[-2:] == ["antigravity", "custom-acp"]
    opencode = table.get("opencode")
    assert opencode.command == "opencode"
    assert opencode.args == ("acp",)
    assert opencode.docs == "https://opencode.ai/docs/acp/"
    assert opencode.license == "MIT"
    assert opencode.config_dir_env == "OPENCODE_CONFIG_DIR"
    assert opencode.resume_command == "cd {cwd} && opencode --session {id}"
    assert opencode.npm_packages == {"2": "@opencode/cli"}


def test_only_opencode_claude_code_codex_and_antigravity_start_verified() -> None:
    table = load_harnesses()

    assert [h.id for h in table.list() if h.verified] == [
        "opencode",
        "claude-code",
        "codex",
        "antigravity",
    ]
    for harness in table.list():
        if harness.id != "custom-acp":
            assert harness.docs, harness.id
            assert harness.license, harness.id


def test_antigravity_is_a_verified_binary_agent_with_its_own_profile() -> None:
    table = load_harnesses()
    antigravity = table.get("antigravity")

    assert (antigravity.label, antigravity.command, antigravity.args) == (
        "Antigravity",
        "agy",
        ("acp",),
    )
    assert antigravity.docs == "https://antigravity.google"
    assert antigravity.license == "proprietary"
    assert antigravity.verified is True
    assert antigravity.via == "binary"
    assert antigravity.profile == "antigravity"
    assert antigravity.requires == ("agy",)
    assert antigravity.config_dir_env == ""
    assert antigravity.supports_endpoint is False
    assert antigravity.login_hint == "agy login"
    assert antigravity.usage == "antigravity-quota"
    assert antigravity.resume_command == "cd {cwd} && agy --conversation {id}"
    # agy updates itself: no CLI fields and no npm package for the update check.
    assert antigravity.cli == ""
    assert antigravity.version_args == ()
    assert antigravity.npm_package == ""
    assert antigravity.update_native == ()
    assert isinstance(pick_profile("antigravity"), AntigravityProfile)


def test_claude_code_is_the_only_harness_that_takes_an_endpoint() -> None:
    table = load_harnesses()
    claude = table.get("claude-code")

    assert [h.id for h in table.list() if h.supports_endpoint] == ["claude-code"]
    assert claude.profile == "claude"
    assert claude.requires == ("claude", "node", "npm")
    assert claude.config_dir_env == "CLAUDE_CONFIG_DIR"
    assert claude.license == "Apache-2.0"
    assert table.get("codex").config_dir_env == "CODEX_HOME"
    assert table.get("codex").requires == ("codex", "node", "npm")
    assert table.get("gemini").config_dir_env == ""


def test_every_profile_name_in_the_table_is_known() -> None:
    for harness in load_harnesses().list():
        assert type(pick_profile(harness.profile)).__name__.lower().startswith(harness.profile), (
            harness.id
        )


def test_claude_and_codex_install_a_pinned_adapter_instead_of_npx() -> None:
    table = load_harnesses()
    codex = table.get("codex")
    claude = table.get("claude-code")

    assert (codex.via, codex.command, codex.requires) == (
        "npm",
        "codex-acp",
        ("codex", "node", "npm"),
    )
    assert codex.package == "@agentclientprotocol/codex-acp@2.3.0"
    assert (claude.via, claude.command) == ("npm", "claude-agent-acp")
    assert claude.package == "@agentclientprotocol/claude-agent-acp@0.97.0"
    assert claude.args == () and codex.args == ()
    assert table.get("opencode").via == "binary"
    # No harness in the table runs through npx any more.
    assert [harness.id for harness in table.list() if harness.via == "npx"] == []
    gemini = table.get("gemini")
    assert (gemini.via, gemini.command, gemini.args) == ("npm", "gemini", ("--acp",))


def test_missing_lists_the_required_commands_not_on_the_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        harnesses_module.shutil,
        "which",
        lambda command, path=None: "/usr/bin/claude" if command == "claude" else None,
    )
    table = load_harnesses()

    assert table.get("claude-code").missing() == ["node", "npm"]
    assert table.get("claude-code").installed() is False
    assert table.get("kimi").missing() == ["kimi"]
    assert table.get("custom-acp").installed() is True


def test_an_unknown_harness_raises() -> None:
    with pytest.raises(KeyError, match="unknown harness"):
        load_harnesses().get("nope")
    assert load_harnesses().find("nope") is None


def test_a_custom_table_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "harnesses.toml"
    path.write_text(
        """
[[harnesses]]
id = "mine"
label = "Mine"
command = "mine"
args = ["acp", "--x"]
docs = "https://example.invalid"
license = "MIT"
verified = false
via = "binary"
npm_packages = { "2" = "@example/cli", "bad" = 3 }
""",
        encoding="utf-8",
        newline="\n",
    )
    table = load_harnesses(path)

    assert [h.id for h in table.list()] == ["mine"]
    assert table.get("mine").args == ("acp", "--x")
    assert table.get("mine").requires == ("mine",)
    assert table.get("mine").npm_packages == {"2": "@example/cli"}


def test_the_profile_resolves_the_command_from_the_table(tmp_path: Path) -> None:
    table = load_harnesses()
    config = EngineConfig(cwd=tmp_path, model="", permission_mode="default", harness="opencode")
    harness = table.get("opencode")
    profile = pick_profile(harness.profile)

    assert profile.command(config, harness) == ("opencode", ("acp",))


def test_a_connection_executable_replaces_the_command(tmp_path: Path) -> None:
    table = load_harnesses()
    harness = table.get("custom-acp")
    config = EngineConfig(
        cwd=tmp_path,
        model="",
        permission_mode="default",
        harness="custom-acp",
        executable="/opt/agent",
        args=("serve",),
    )

    assert pick_profile(harness.profile).command(config, harness) == ("/opt/agent", ("serve",))
