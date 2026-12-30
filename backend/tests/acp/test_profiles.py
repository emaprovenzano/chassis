"""The harness profiles: the hooks of the generic, OpenCode and Claude Code profiles."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from chassis.engines.acp_settings import agent_mode
from chassis.engines.base import EngineConfig, SessionCapabilities
from chassis.engines.profiles import pick_profile
from chassis.engines.profiles.antigravity import AntigravityProfile
from chassis.engines.profiles.claude import ClaudeProfile
from chassis.engines.profiles.codex import CodexProfile
from chassis.engines.profiles.generic import GenericProfile
from chassis.engines.profiles.opencode import OpenCodeProfile
from chassis.engines.profiles.opencode_policy import ENV_VAR
from fake_cli import fake_cli


def config(tmp_path: Path, **extra) -> EngineConfig:
    return EngineConfig(
        cwd=tmp_path, model=extra.pop("model", ""), permission_mode="default", **extra
    )


def test_the_profile_follows_the_name_in_the_harness_row() -> None:
    assert isinstance(pick_profile("claude"), ClaudeProfile)
    assert isinstance(pick_profile("opencode"), OpenCodeProfile)
    assert isinstance(pick_profile("antigravity"), AntigravityProfile)
    assert isinstance(pick_profile("codex"), CodexProfile)
    assert isinstance(pick_profile("generic"), GenericProfile)
    assert isinstance(pick_profile("unheard-of"), GenericProfile)
    assert isinstance(pick_profile(None), GenericProfile)


def test_codex_maps_its_modes_and_never_picks_full_access() -> None:
    profile = CodexProfile()
    modes = ("read-only", "workspace-write", "agent", "agent-full-access")

    assert profile.mode_id("default", modes) == "read-only"
    assert profile.mode_id("acceptEdits", modes) == "workspace-write"
    assert profile.mode_id("auto", modes) == "agent"
    assert profile.permission_modes(modes) == ("default", "acceptEdits", "auto")
    for mode in ("default", "acceptEdits", "auto"):
        assert profile.mode_id(mode, ("agent-full-access",)) is None


def test_codex_extends_generic_and_keeps_its_repo_config_refusal() -> None:
    assert issubclass(CodexProfile, GenericProfile)
    assert GenericProfile.refuses_repo_config is True
    assert CodexProfile.refuses_repo_config is True
    assert ClaudeProfile.refuses_repo_config is False
    assert OpenCodeProfile.refuses_repo_config is False
    assert AntigravityProfile.refuses_repo_config is False


def test_the_generic_profile_adds_nothing(tmp_path: Path) -> None:
    profile = GenericProfile()
    cfg = config(tmp_path, model="m", system_prompt_append="p")
    caps = SessionCapabilities(system_prompt=True)

    assert profile.environment(cfg, {}) == {}
    assert profile.session_params(cfg, caps) == {}
    assert not profile.model_in_params(cfg)
    assert not profile.prompt_in_params(cfg, caps)
    assert profile.mode_id("plan", ("plan", "default")) is None
    assert profile.rate_limits({"_meta": {"_claude/rateLimit": {"rateLimitType": "x"}}}) == []
    profile.cleanup()


def test_opencode_gets_its_permission_policy_merged_over_an_inherited_one(tmp_path: Path) -> None:
    inherited = json.dumps({"theme": "dark", "permission": {"webfetch": "allow"}})
    cfg = config(tmp_path, kind="reasoning", write_roots=(tmp_path / "meta", tmp_path / "cl"))

    extra = OpenCodeProfile().environment(cfg, {ENV_VAR: inherited})

    assert list(extra) == [ENV_VAR]
    document = json.loads(extra[ENV_VAR])
    assert document["theme"] == "dark"
    assert document["permission"]["webfetch"] == "ask"
    assert document["permission"]["edit"][f"{(tmp_path / 'meta').as_posix()}/**"] == "allow"
    # the roots are inside the session's cwd: their project-relative patterns are there too
    assert document["permission"]["edit"]["meta/**"] == "allow"
    assert "cl/**" not in document["permission"]["edit"]
    assert OpenCodeProfile().session_params(cfg, SessionCapabilities()) == {}


def test_claude_runs_the_users_binary_without_the_optional_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_EXECUTABLE", "/opt/claude")

    assert ClaudeProfile().environment(config(tmp_path), {}) == {
        "CLAUDE_CODE_EXECUTABLE": "/opt/claude",
        "npm_config_omit": "optional",
    }


def test_claude_params_say_what_they_carry_without_side_effects(tmp_path: Path) -> None:
    profile = ClaudeProfile()
    cfg = config(tmp_path, model="opus", system_prompt_append="be brief", env={"A": "1"})
    with_prompt = SessionCapabilities(system_prompt=True)

    assert profile.model_in_params(cfg) and not profile.model_in_params(config(tmp_path))
    assert profile.prompt_in_params(cfg, with_prompt)
    assert not profile.prompt_in_params(cfg, SessionCapabilities())
    params = profile.session_params(cfg, with_prompt)
    assert params["_meta"]["claudeCode"]["options"] == {
        "env": {"A": "1"},
        "model": "opus",
        "settings": {
            "autoMemoryEnabled": False,
            "permissions": {"deny": ["EnterPlanMode"]},
        },
    }
    assert params["systemPrompt"]["content"] == [{"type": "text", "text": "be brief"}]
    assert "systemPrompt" not in profile.session_params(cfg, SessionCapabilities())


def test_claude_and_opencode_enforce_no_tools_in_their_profiles() -> None:
    assert ClaudeProfile().enforces_no_tools is True
    assert OpenCodeProfile().enforces_no_tools is True
    assert GenericProfile().enforces_no_tools is False
    assert AntigravityProfile().enforces_no_tools is False


def test_claude_modes_use_the_agents_own_names() -> None:
    profile = ClaudeProfile()
    modes = ("default", "acceptEdits", "plan")

    assert profile.mode_id("acceptEdits", modes) == "acceptEdits"
    assert profile.mode_id("plan", modes) == "plan"
    assert profile.mode_id("bypassPermissions", modes) is None


def test_permission_modes_are_only_the_ones_the_agent_really_has() -> None:
    claude = ClaudeProfile().permission_modes(
        ("default", "acceptEdits", "plan", "auto", "bypassPermissions")
    )
    assert claude == ("default", "acceptEdits", "auto")
    opencode = OpenCodeProfile().permission_modes(("build", "plan"))
    assert opencode == ("default", "auto")
    assert GenericProfile().permission_modes(
        ("read-only", "workspace-write", "agent", "agent-full-access")
    ) == ("default", "auto")
    assert all("plan" not in modes for modes in (claude, opencode))


def test_antigravity_modes_use_its_own_ids_and_never_auto() -> None:
    profile = AntigravityProfile()
    modes = ("default", "accept-edits", "auto", "plan")

    assert profile.mode_id("default", modes) == "default"
    assert profile.mode_id("acceptEdits", modes) == "accept-edits"
    assert profile.mode_id("plan", modes) is None
    # each id only when agy offers it; anything else keeps the generic rule
    assert profile.mode_id("default", ("auto",)) is None
    assert profile.mode_id("acceptEdits", ("default", "auto", "plan")) is None
    assert profile.permission_modes(modes) == ("default", "acceptEdits", "auto")
    assert profile.permission_modes(("default", "accept-edits", "auto")) == (
        "default",
        "acceptEdits",
        "auto",
    )


def test_antigravity_recognizes_only_the_chassis_tools_it_wraps() -> None:
    profile = AntigravityProfile()
    wrapped = {
        "name": "call_mcp_tool",
        "rawInput": {"ServerName": "chassis", "ToolName": "mem_read", "Arguments": {}},
    }

    assert profile.own_tool(wrapped) == "mem_read"
    assert profile.own_tool({**wrapped, "rawInput": {"ServerName": "other"}}) is None
    assert (
        profile.own_tool(
            {
                "name": "call_mcp_tool",
                "rawInput": {"ServerName": "chassis", "ToolName": "rm", "Arguments": {}},
            }
        )
        is None
    )
    assert profile.own_tool({"name": "call_mcp_tool"}) is None
    assert profile.own_tool({"name": "call_mcp_tool", "rawInput": "x"}) is None
    assert (
        profile.own_tool(
            {
                "name": "run_command",
                "rawInput": {"ServerName": "chassis", "ToolName": "mem_read"},
            }
        )
        is None
    )
    assert profile.own_tool(None) is None


def test_codex_recognizes_only_the_chassis_tools_it_calls() -> None:
    profile = CodexProfile()
    call = {
        "toolCallId": "exec-5162",
        "kind": "execute",
        "title": "mcp.chassis.mem_read",
        "status": "in_progress",
        "rawInput": {"server": "chassis", "tool": "mem_read", "arguments": {}},
        "_meta": {"is_mcp_tool_call": True},
    }

    assert profile.own_tool(call) == "mem_read"
    assert profile.own_tool({**call, "rawInput": {"server": "altro", "tool": "mem_read"}}) is None
    assert (
        profile.own_tool(
            {
                **call,
                "title": "mcp.chassis.rm",
                "rawInput": {"server": "chassis", "tool": "rm", "arguments": {}},
            }
        )
        is None
    )
    assert profile.own_tool({**call, "_meta": None}) is None
    assert profile.own_tool({**call, "title": "something else"}) is None
    assert profile.own_tool({**call, "name": "mcp.chassis.mem_read"}) is None
    assert profile.own_tool(None) is None


def test_claude_rate_limits_come_from_the_update_meta() -> None:
    profile = ClaudeProfile()
    update = {
        "_meta": {
            "_claude/rateLimit": {
                "unifiedWindows": {"five_hour": {"utilization": 0.4, "status": "allowed"}}
            }
        }
    }

    [line] = profile.rate_limits(update)
    assert (line["type"], line["rate_limit_type"], line["utilization"]) == (
        "rate_limit",
        "five_hour",
        0.4,
    )
    assert profile.rate_limits({"sessionUpdate": "agent_message_chunk"}) == []


def test_claude_removes_the_settings_file_of_an_isolated_session(tmp_path: Path) -> None:
    profile = ClaudeProfile()
    cfg = config(
        tmp_path,
        env={"ANTHROPIC_BASE_URL": "https://example.invalid"},
        isolate_settings=True,
        settings_dir=tmp_path / "settings",
    )

    path = Path(
        profile.session_params(cfg, SessionCapabilities())["_meta"]["claudeCode"]["options"][
            "settings"
        ]
    )
    assert path.exists()
    if os.name == "posix":  # Windows has no owner-only file mode to check
        assert os.stat(path).st_mode & 0o777 == 0o600

    profile.cleanup()
    assert not path.exists()


def test_codex_is_started_with_the_path_of_the_users_own_codex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.engines.harnesses import load_harnesses

    table = load_harnesses()
    codex = table.get("codex")
    fake = fake_cli(tmp_path, "codex")
    monkeypatch.setenv("PATH", str(tmp_path))
    profile = pick_profile(codex.profile)

    codex_path = profile.connection_env(config(tmp_path), codex)["CODEX_PATH"]
    assert os.path.normcase(codex_path) == os.path.normcase(str(fake))
    for other in table.list():
        if other.id != "codex":
            assert "CODEX_PATH" not in pick_profile(other.profile).connection_env(
                config(tmp_path), other
            )


def test_codex_without_codex_on_path_is_missing_and_gets_no_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.engines.harnesses import load_harnesses

    codex = load_harnesses().get("codex")
    monkeypatch.setenv("PATH", str(tmp_path))

    assert "codex" in codex.missing()
    assert "CODEX_PATH" not in pick_profile(codex.profile).connection_env(config(tmp_path), codex)


def _fake_opencode(monkeypatch: pytest.MonkeyPatch, answers: dict[str, object]) -> None:
    """``opencode api GET <path>`` answers per path; another argv gets a plain line."""
    from chassis.engines.profiles import opencode as module

    monkeypatch.setattr(module, "resolve_executable", lambda name: name)
    # The retry waits a few seconds in production; the fake answer comes at once.
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        if "api" in argv:
            assert argv == ["opencode", "api", "GET", argv[-1]]
        else:
            assert argv == ["opencode", "--standalone", "models"]
        answer = answers.get(argv[-1] if "api" in argv else "models")
        text = answer if isinstance(answer, str) else json.dumps(answer or {})
        return subprocess.CompletedProcess(argv, 0, stdout=text, stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)


def test_opencode_models_come_from_its_api_with_their_sections_and_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The section ("OpenCode Go") and the name as OpenCode writes them."""
    _fake_opencode(
        monkeypatch,
        {
            "/api/provider": {
                "data": [
                    {"id": "opencode", "name": "ada / OpenCode"},
                    {"id": "opencode-go", "name": "OpenCode Go"},
                ]
            },
            "/api/model": {
                "data": [
                    {
                        "id": "glm-5.4",
                        "modelID": "glm-5.4",
                        "providerID": "opencode-go",
                        "name": "GLM-5.4",
                    },
                    {
                        "id": "deepseek-v4.1-flash",
                        "modelID": "deepseek-v4.1-flash",
                        "providerID": "opencode-go",
                        "name": "DeepSeek V4.1 Flash 1017",
                    },
                    {
                        "id": "kimi-k3",
                        "modelID": "kimi-k3",
                        "providerID": "opencode",
                        "name": "Kimi K3",
                    },
                ]
            },
        },
    )

    listing = OpenCodeProfile().list_models("opencode", {})

    assert [(row.id, row.label, row.section) for row in listing.models] == [
        ("opencode-go/glm-5.4", "GLM-5.4", "OpenCode Go"),
        ("opencode-go/deepseek-v4.1-flash", "DeepSeek V4.1 Flash 1017", "OpenCode Go"),
        ("opencode/kimi-k3", "Kimi K3", "ada / OpenCode"),
    ]


def _fixture(name: str) -> object:
    """A piece of ``opencode api GET`` as OpenCode answered it (headers stripped)."""
    path = Path(__file__).parent.parent / "fixtures" / "opencode" / name
    return json.loads(path.read_text(encoding="utf-8"))


def test_opencode_models_follow_the_order_of_its_own_dialog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The order of OpenCode 2.4.4's "Search models" dialog (helpers li()/vn())."""
    _fake_opencode(
        monkeypatch,
        {
            "/api/model": {"data": _fixture("models_2_4_4.json")},
            "/api/provider": {"data": _fixture("providers_2_4_4.json")},
        },
    )

    listing = OpenCodeProfile().list_models("opencode", {})

    assert [row.label for row in listing.models[:10]] == [
        "Beam Contributor",
        "Iceman Contributor Free",
        "MiniMax M4",
        "GLM-5.4",
        "Hy4 flash",
        "Step 5",
        "Qwen4 Max",
        "Hy4",
        "LongCat-2.5",
        "Kimi K3.1 Pro",
    ]
    assert [row.section for row in listing.models[:2]] == ["OpenCode Go", "OpenCode Go"]
    assert [row.section for row in listing.models].count("OpenCode Go") == 31
    assert [row.section for row in listing.models].count("Free") == 10
    assert listing.models[30].id == "opencode-go/deepseek-v4-pro"
    # The free models of provider `opencode` are the last section, as in the dialog.
    assert [row.section for row in listing.models[-10:]] == ["Free"] * 10


def test_opencode_drops_deprecated_models(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_opencode(
        monkeypatch,
        {
            "/api/provider": {
                "data": [
                    {"id": "opencode", "name": "ada / OpenCode"},
                    {"id": "opencode-go", "name": "OpenCode Go"},
                ]
            },
            "/api/model": {
                "data": [
                    {"id": "old", "providerID": "opencode-go", "status": "deprecated"},
                    {
                        "id": "glm-5.4",
                        "providerID": "opencode-go",
                        "cost": [{"input": 1, "output": 1}],
                    },
                    {
                        "id": "free-one",
                        "providerID": "opencode",
                        "cost": [{"input": 0, "output": 0}],
                    },
                ]
            },
        },
    )

    listing = OpenCodeProfile().list_models("opencode", {})

    assert [(row.id, row.section) for row in listing.models] == [
        ("opencode-go/glm-5.4", "OpenCode Go"),
        ("opencode/free-one", "Free"),
    ]


def test_opencode_falls_back_to_its_models_command(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_opencode(
        monkeypatch,
        {
            "/api/provider": "not json",
            "/api/model": "boom",
            "models": "opencode-go/glm-5.4\nopencode/kimi-k3\n",
        },
    )

    listing = OpenCodeProfile().list_models("opencode", {})

    assert [row.id for row in listing.models] == ["opencode-go/glm-5.4", "opencode/kimi-k3"]
    assert [row.section for row in listing.models] == ["", ""]
    assert listing.fallback is True


def test_opencode_tries_its_api_again_before_falling_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The service may still be starting when chassis asks."""
    from chassis.engines.profiles import opencode as module

    answers = {
        "/api/provider": {"data": [{"id": "opencode-go", "name": "OpenCode Go"}]},
        "/api/model": {
            "data": [
                {"id": "glm-5.4", "providerID": "opencode-go", "name": "GLM-5.4"},
            ]
        },
        "models": "opencode-go/glm-5.4\n",
    }
    calls: list[str] = []
    monkeypatch.setattr(module, "resolve_executable", lambda name: name)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        if "api" in argv:
            assert argv[:3] == ["opencode", "api", "GET"]
        answer = answers.get(argv[-1] if "api" in argv else "models")
        if argv[-1] == "/api/model" and not calls.count("/api/model"):
            calls.append("/api/model")
            text = "service starting"
        elif argv[-1] == "/api/model":
            calls.append("/api/model")
            text = json.dumps(answer)
        else:
            text = answer if isinstance(answer, str) else json.dumps(answer or {})
        return subprocess.CompletedProcess(argv, 0, stdout=text, stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)

    listing = OpenCodeProfile().list_models("opencode", {})

    assert calls == ["/api/model", "/api/model"]
    assert [(row.id, row.section) for row in listing.models] == [
        ("opencode-go/glm-5.4", "OpenCode Go")
    ]
    assert listing.fallback is False


def test_claude_restricted_loads_only_the_user_settings(tmp_path: Path) -> None:
    """Point 0 showed ["user"] drops project hooks, MCP servers and CLAUDE.md."""
    caps = SessionCapabilities()
    restricted = ClaudeProfile().session_params(config(tmp_path, restricted=True), caps)
    trusted = ClaudeProfile().session_params(config(tmp_path), caps)

    assert restricted["_meta"]["claudeCode"]["options"]["settingSources"] == ["user"]
    assert "settingSources" not in trusted["_meta"]["claudeCode"]["options"]


def test_opencode_restricted_disables_the_project_config(tmp_path: Path) -> None:
    restricted = OpenCodeProfile().environment(config(tmp_path, restricted=True), {})
    trusted = OpenCodeProfile().environment(config(tmp_path), {})

    assert restricted["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert "OPENCODE_DISABLE_PROJECT_CONFIG" not in trusted


def test_auto_is_offered_for_every_profile() -> None:
    for profile in (ClaudeProfile(), OpenCodeProfile(), AntigravityProfile()):
        modes = profile.permission_modes(("default", "acceptEdits", "plan"))
        assert "auto" in modes and "plan" not in modes


def test_auto_runs_agents_in_accept_edits_only_when_they_have_it() -> None:
    assert agent_mode("auto", ("default", "acceptEdits"), ClaudeProfile()) == "acceptEdits"
    assert agent_mode("auto", ("default", "accept-edits"), AntigravityProfile()) == "acceptEdits"
    assert agent_mode("auto", ("default", "plan"), ClaudeProfile()) == "default"
    assert agent_mode("auto", ("build", "plan"), OpenCodeProfile()) == "default"
    for mode in ("default", "acceptEdits"):
        assert agent_mode(mode, ("build", "plan"), OpenCodeProfile()) == mode


def test_only_claude_and_codex_have_a_reviewer_mode() -> None:
    claude_modes = ("default", "acceptEdits", "auto")
    codex_modes = ("read-only", "workspace-write", "agent", "agent-full-access")

    assert ClaudeProfile().review_mode_id(claude_modes) == "auto"
    assert ClaudeProfile().review_mode_id(("default", "acceptEdits")) is None
    assert CodexProfile().review_mode_id(codex_modes) == "agent"
    assert CodexProfile().review_mode_id(("read-only", "workspace-write")) is None
    for profile in (OpenCodeProfile(), AntigravityProfile(), GenericProfile()):
        assert profile.review_mode_id(claude_modes) is None


def test_auto_uses_the_reviewer_when_the_agent_has_one() -> None:
    claude_modes = ("default", "acceptEdits", "auto")
    codex_modes = ("read-only", "workspace-write", "agent", "agent-full-access")

    assert agent_mode("auto", claude_modes, ClaudeProfile()) == "auto"
    assert agent_mode("auto", codex_modes, CodexProfile()) == "agent"
    assert agent_mode("auto", ("default", "accept-edits", "auto"), AntigravityProfile()) == (
        "acceptEdits"
    )
    assert agent_mode("auto", ("build", "plan"), OpenCodeProfile()) == "default"


def test_a_connection_with_its_own_endpoint_never_uses_the_reviewer() -> None:
    modes = ("default", "acceptEdits", "auto")

    assert agent_mode("auto", modes, ClaudeProfile(), isolated=True) == "acceptEdits"
    assert agent_mode("auto", ("default", "auto"), ClaudeProfile(), isolated=True) == "default"


def test_opencode_runs_its_model_commands_in_the_neutral_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.core import userdirs
    from chassis.engines.profiles import opencode as module

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(module, "resolve_executable", lambda name: name)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    seen: list[object] = []

    def run(argv, **kwargs):  # noqa: ANN001, ANN202
        seen.append(kwargs.get("cwd"))
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)

    OpenCodeProfile().list_models("opencode", {})

    assert seen and set(seen) == {userdirs.neutral_dir()}


def test_opencode_worker_gets_memory_and_context_denies_from_protected_paths(
    tmp_path: Path,
) -> None:
    meta = tmp_path / ".chassis"
    protected = (meta / "memory", meta / "context")
    cfg = config(tmp_path, kind="worker", protected_paths=protected)

    trusted = json.loads(OpenCodeProfile().environment(cfg, {})[ENV_VAR])
    restricted_cfg = config(tmp_path, kind="worker", protected_paths=protected, restricted=True)
    restricted = json.loads(OpenCodeProfile().environment(restricted_cfg, {})[ENV_VAR])

    for document in (trusted, restricted):
        edit = document["permission"]["edit"]
        assert edit[f"{(meta / 'memory').as_posix()}/**"] == "deny"
        assert edit[f"{(meta / 'context').as_posix()}/**"] == "deny"
        assert edit[".chassis/memory/**"] == "deny"
        assert edit[".chassis/context/**"] == "deny"
    assert trusted["permission"]["edit"]["*"] == "allow"
    assert restricted["permission"]["edit"]["*"] == "ask"
