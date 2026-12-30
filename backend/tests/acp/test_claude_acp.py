"""Claude Code through ACP: the engine against the fake agent."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from chassis.core.pathutil import claude_absolute
from chassis.engines.acp import AcpEngine, AcpEngineSession
from chassis.engines.acp_common import AcpStartError
from chassis.engines.base import EngineConfig, EngineMessage
from chassis.engines.harnesses import Harness, HarnessTable
from chassis.engines.profiles.claude import (
    ClaudeProfile,
    claude_executable,
    permission_rules,
    rate_limit_lines,
)

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"


def run(coro, timeout: float = 20.0):
    return asyncio.run(asyncio.wait_for(coro, timeout))


def config(tmp_path: Path, **extra: Any) -> EngineConfig:
    env = {"CHASSIS_FAKE_ACP_LOG": str(tmp_path / "fake.log"), **extra.pop("env", {})}
    return EngineConfig(
        cwd=tmp_path,
        model="",
        permission_mode=extra.pop("permission_mode", "default"),
        env=env,
        harness="claude-code",
        executable=sys.executable,
        args=(str(FAKE_AGENT),),
        **extra,
    )


def claude_session(cfg: EngineConfig) -> AcpEngineSession:
    return AcpEngineSession(cfg, sys.executable, (str(FAKE_AGENT),), ClaudeProfile())


def received(tmp_path: Path, method: str) -> list[dict[str, Any]]:
    lines = (tmp_path / "fake.log").read_text(encoding="utf-8").splitlines()
    found = []
    for line in lines:
        message = json.loads(line).get("recv")
        if isinstance(message, dict) and message.get("method") == method:
            found.append(message["params"])
    return found


@pytest.fixture()
def fake_claude(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    binary = tmp_path / ("claude.exe" if os.name == "nt" else "claude")
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.delenv("CLAUDE_CODE_EXECUTABLE", raising=False)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    binary.chmod(0o755)
    return str(binary)


def test_the_agent_gets_the_users_claude_and_no_optional_binary(
    tmp_path: Path, fake_claude: str
) -> None:
    async def scenario():
        session = claude_session(config(tmp_path))
        env = session._environment()
        return env

    env = run(scenario())
    assert os.path.normcase(env["CLAUDE_CODE_EXECUTABLE"]) == os.path.normcase(fake_claude)
    assert env["npm_config_omit"] == "optional"


def test_a_missing_claude_is_a_readable_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_CODE_EXECUTABLE", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(AcpStartError, match="Claude Code is not installed"):
        claude_executable()


def test_missing_node_is_a_readable_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    table = HarnessTable(
        [Harness(id="claude-code", label="Claude", command="npx", args=("-y",), profile="claude")]
    )
    with pytest.raises(AcpStartError, match="Node.js"):
        run(AcpEngine(table).start(config(tmp_path)))


def test_options_and_deny_rules_travel_in_meta_on_new_and_resume(
    tmp_path: Path, fake_claude: str
) -> None:
    memory = tmp_path / "meta" / "memory"
    cfg = config(
        tmp_path,
        env={"ANTHROPIC_BASE_URL": "https://example.invalid", "FAKE_ACP_RESUME": "1"},
        protected_paths=(memory,),
        disabled_mcp=("chassis-mem",),
    )

    async def scenario(extra: dict[str, Any]):
        session = claude_session(EngineConfig(**{**cfg.__dict__, **extra}))
        await session.open()
        await session.close()

    run(scenario({}))
    run(scenario({"resume_session_id": "fake-acp-session"}))
    new = received(tmp_path, "session/new")[0]["_meta"]["claudeCode"]["options"]
    resume = received(tmp_path, "session/resume")[0]["_meta"]["claudeCode"]["options"]
    assert new == resume
    assert new["env"]["ANTHROPIC_BASE_URL"] == "https://example.invalid"
    settings = new["settings"]
    assert settings["disabledMcpjsonServers"] == ["chassis-mem"]
    assert settings["permissions"]["deny"] == [
        "EnterPlanMode",
        f"Edit({claude_absolute(memory.resolve())}/**)",
    ]


def test_the_orchestrator_prompt_is_a_system_prompt_when_advertised(
    tmp_path: Path, fake_claude: str
) -> None:
    async def scenario(env: dict[str, str]):
        cfg = config(
            tmp_path, env=env, system_prompt_append="be the orchestrator", kind="reasoning"
        )
        session = claude_session(cfg)
        await session.open()
        await session.send("hello")
        async for item in session:
            if isinstance(item, EngineMessage) and item.data.get("type") == "turn_end":
                break
        await session.close()

    run(scenario({"FAKE_ACP_SYSPROMPT": "1"}))
    assert received(tmp_path, "session/new")[0]["systemPrompt"] == {
        "mode": "append",
        "content": [{"type": "text", "text": "be the orchestrator"}],
    }
    prompt = received(tmp_path, "session/prompt")[0]["prompt"]
    assert [block["text"] for block in prompt] == ["hello"]


def test_without_the_capability_the_prompt_keeps_the_preamble(
    tmp_path: Path, fake_claude: str
) -> None:
    async def scenario():
        cfg = config(tmp_path, system_prompt_append="be the orchestrator", kind="reasoning")
        session = claude_session(cfg)
        await session.open()
        await session.send("hello")
        async for item in session:
            if isinstance(item, EngineMessage) and item.data.get("type") == "turn_end":
                break
        await session.close()

    run(scenario())
    assert "systemPrompt" not in received(tmp_path, "session/new")[0]
    prompt = received(tmp_path, "session/prompt")[0]["prompt"]
    assert len(prompt) == 2 and "be the orchestrator" in prompt[0]["text"]


def test_a_rate_limit_and_the_cost_reach_the_session(tmp_path: Path, fake_claude: str) -> None:
    async def scenario():
        session = claude_session(config(tmp_path))
        await session.open()
        await session.send("ratelimit")
        seen: list[dict[str, Any]] = []
        async for item in session:
            if isinstance(item, EngineMessage):
                seen.append(item.data)
                if item.data.get("type") == "turn_end":
                    break
        await session.close()
        return seen

    seen = run(scenario())
    limits = [line for line in seen if line.get("type") == "rate_limit"]
    assert limits == [
        {
            "type": "rate_limit",
            "status": "allowed",
            "rate_limit_type": "five_hour",
            "utilization": 0.42,
            "resets_at": 1900000000,
            "overage_status": None,
            "overage_resets_at": None,
        }
    ]
    usage = [
        line["update"]
        for line in seen
        if line.get("type") == "update" and line["update"].get("sessionUpdate") == "usage_update"
    ]
    assert usage[0]["cost"] == {"amount": 0.25, "currency": "USD"}


def test_rate_limit_lines_read_the_unified_windows_and_snake_case() -> None:
    lines = rate_limit_lines(
        {
            "rateLimitType": "five_hour",
            "unifiedWindows": {
                "five_hour": {"utilization": 0.33, "resetsAt": 10, "status": "allowed"},
                "seven_day": {"utilization": 0.47, "resetsAt": 20, "status": "allowed"},
            },
        }
    )
    assert [(x["rate_limit_type"], x["utilization"], x["resets_at"]) for x in lines] == [
        ("five_hour", 0.33, 10),
        ("seven_day", 0.47, 20),
    ]
    plain = rate_limit_lines({"rate_limit_type": "seven_day", "utilization": 0.1})
    assert [x["rate_limit_type"] for x in plain] == ["seven_day"]
    assert rate_limit_lines({"utilization": 0.1}) == []


def test_the_rules_deny_memory_and_ask_for_every_edit_of_a_guarded_session(
    tmp_path: Path,
) -> None:
    cwd = tmp_path / "project"
    meta = tmp_path / "meta"
    for folder in (cwd, meta):
        folder.mkdir()
    user_memory = tmp_path / "user-memory"
    base = EngineConfig(cwd=cwd, model="", permission_mode="default")
    assert permission_rules(base) == {"deny": ["EnterPlanMode"]}
    guarded = EngineConfig(
        cwd=cwd,
        model="",
        permission_mode="default",
        write_roots=(meta,),
        protected_paths=(meta / "memory",),
        user_memory_dir=user_memory,
    )
    rules = permission_rules(guarded)
    assert rules["deny"] == [
        "EnterPlanMode",
        f"Edit({claude_absolute((meta / 'memory').resolve())}/**)",
        f"Edit({claude_absolute(user_memory.resolve())}/**)",
    ]
    assert rules["ask"] == ["Edit(//**)"]
    assert "allow" not in rules  # no kind: no chassis session

    from dataclasses import replace

    # chassis answers its own shell commands itself (sessions/own_commands.py): no prefix rule.
    assert "allow" not in permission_rules(replace(guarded, kind="worker"))
    assert "allow" not in permission_rules(replace(guarded, kind="reasoning"))

    read_root = tmp_path / "worktrees"
    reading = permission_rules(replace(guarded, kind="reasoning", read_roots=(read_root,)))
    rule = f"Read({claude_absolute(Path(os.path.realpath(read_root)))}/**)"
    assert reading["allow"] == [rule]
    assert reading["ask"] == ["Edit(//**)"]  # an edit in a worktree still asks


def test_other_projects_are_denied_except_one_around_or_inside_this_project(
    tmp_path: Path,
) -> None:
    outer = tmp_path / "outer"
    project = outer / "project"
    worktrees = outer / "worktrees"
    other = tmp_path / "other"
    nested = project / "packages" / "nested"
    for folder in (project, worktrees, other, nested):
        folder.mkdir(parents=True)

    config = EngineConfig(
        cwd=project,
        model="",
        permission_mode="default",
        other_projects=lambda: (outer, other, nested),
        own_roots=(worktrees,),
    )

    rules = permission_rules(config)

    assert rules["deny"] == [
        "EnterPlanMode",
        f"Edit({claude_absolute(other.resolve())}/**)",
    ]


def test_enter_plan_mode_is_denied_in_every_session(tmp_path: Path) -> None:
    plain = permission_rules(config(tmp_path))
    assert "EnterPlanMode" in plain["deny"]

    without_tools = permission_rules(config(tmp_path, no_tools=True))
    assert "EnterPlanMode" in without_tools["deny"]


def test_a_chassis_permission_mode_the_agent_names_is_set_as_that_mode(
    tmp_path: Path, fake_claude: str
) -> None:
    async def scenario():
        cfg = config(tmp_path, env={"FAKE_ACP_CLAUDE_MODES": "1"}, permission_mode="acceptEdits")
        session = claude_session(cfg)
        await session.open()
        await session.set_permission_mode("default")
        await session.close()

    run(scenario())
    modes = [params["modeId"] for params in received(tmp_path, "session/set_mode")]
    assert modes == ["acceptEdits"]
