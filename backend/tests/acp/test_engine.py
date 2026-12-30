"""The ACP engine against the fake agent: setup, settings, prompt, permissions, cancel, resume."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from chassis.acp.jsonrpc import AcpProtocolError
from chassis.engines.acp import AcpEngine, AcpStartError
from chassis.engines.acp_settings import AcpSettings
from chassis.engines.base import EngineConfig, EngineMessage, PermissionDecision, PermissionRequest
from chassis.engines.harnesses import Harness, HarnessTable
from chassis.engines.profiles.generic import GenericProfile

FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"
SECRET = "fake-secret-value-0123456789"
HARNESSES = HarnessTable(
    [
        Harness(id="fake", label="Fake agent"),
        Harness(
            id="claude",
            label="Claude Code",
            command=sys.executable,
            args=(str(FAKE_AGENT),),
            profile="claude",
        ),
        Harness(id="antigravity", label="Antigravity", profile="antigravity"),
        Harness(id="opencode", label="OpenCode", profile="opencode"),
        Harness(id="codex", label="Codex", profile="codex"),
    ]
)

CODEX_MODES = "read-only,workspace-write,agent,agent-full-access"


def acp_engine() -> AcpEngine:
    """The engine over a two-row table: a plain agent and OpenCode; the command is the fake's."""
    return AcpEngine(HARNESSES)


def run(coro, timeout: float = 20.0):
    return asyncio.run(asyncio.wait_for(coro, timeout))


def make_config(
    tmp_path: Path,
    *,
    log: Path | None = None,
    env: dict[str, str] | None = None,
    model: str = "",
    harness: str = "fake",
    permission_mode: str = "default",
    secrets: tuple[str, ...] = (),
    resume: str | None = None,
    config_options: dict[str, str | bool] | None = None,
    mcp_servers: dict[str, Any] | None = None,
    fork: bool = False,
    disabled_mcp: tuple[str, ...] = (),
    no_tools: bool = False,
    endpoint: str | None = None,
) -> EngineConfig:
    full_env = {"CHASSIS_FAKE_ACP_LOG": str(log or tmp_path / "fake.log")}
    full_env.update(env or {})
    return EngineConfig(
        cwd=tmp_path,
        model=model,
        permission_mode=permission_mode,
        env=full_env,
        harness=harness,
        executable=sys.executable,
        args=(str(FAKE_AGENT),),
        config_options=config_options or {},
        secrets=secrets,
        resume_session_id=resume,
        mcp_servers=mcp_servers or {},
        fork_session=fork,
        disabled_mcp=disabled_mcp,
        no_tools=no_tools,
        endpoint=endpoint,
    )


def records(log: Path) -> list[dict[str, Any]]:
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def methods(log: Path) -> list[str]:
    found: list[str] = []
    for entry in records(log):
        message = entry.get("recv")
        if isinstance(message, dict) and isinstance(message.get("method"), str):
            found.append(message["method"])
    return found


def params_for(log: Path, method: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for entry in records(log):
        message = entry.get("recv")
        if isinstance(message, dict) and message.get("method") == method:
            found.append(message.get("params") or {})
    return found


async def drain(session, *, timeout: float = 0.5) -> list[dict[str, Any]]:
    """Messages already waiting in the queue (setup notices, before any prompt)."""
    messages: list[dict[str, Any]] = []
    try:
        async with asyncio.timeout(timeout):
            async for item in session:
                if isinstance(item, EngineMessage):
                    messages.append(item.data)
    except TimeoutError:
        return messages
    return messages


async def collect(
    session, *, until: str = "turn_end", timeout: float = 15.0
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []

    async def pump() -> None:
        async for item in session:
            if isinstance(item, EngineMessage):
                messages.append(item.data)
                if item.data.get("type") == until:
                    return

    await asyncio.wait_for(pump(), timeout)
    return messages


def updates(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        message["update"]
        for message in messages
        if message.get("type") == "update" and isinstance(message.get("update"), dict)
    ]


def test_settings_are_applied_in_order_mode_model_then_extras(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="antigravity",
                env={"FAKE_ACP_MODES": "default,accept-edits", "FAKE_ACP_CURRENT_MODE": "default"},
                model="fake-model-2",
                permission_mode="acceptEdits",
                config_options={"thought_level": "high"},
            )
        )
        try:
            return session.session_id
        finally:
            await session.close()

    assert run(scenario()) == "fake-acp-session"
    assert methods(log)[:5] == [
        "initialize",
        "session/new",
        "session/set_mode",
        "session/set_config_option",
        "session/set_config_option",
    ]
    assert params_for(log, "session/set_mode")[0]["modeId"] == "accept-edits"
    config_calls = params_for(log, "session/set_config_option")
    assert config_calls[0]["configId"] == "model"
    assert config_calls[0]["value"] == "fake-model-2"
    assert config_calls[1]["configId"] == "thought_level"
    assert config_calls[1]["value"] == "high"


def test_the_mode_can_come_from_a_config_option(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario(mode: str):
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={"FAKE_ACP_MODE_OPTION": "1", "FAKE_ACP_CURRENT_MODE": "plan"},
                permission_mode=mode,
            )
        )
        await session.close()

    run(scenario("default"))
    calls = params_for(log, "session/set_config_option")
    assert calls[0]["configId"] == "mode"
    assert calls[0]["value"] == "build"
    assert "session/set_mode" not in methods(log)


@pytest.mark.parametrize(
    ("harness", "modes", "current", "endpoint", "expected"),
    [
        ("claude", "default,acceptEdits,auto", "default", None, "auto"),
        (
            "claude",
            "default,acceptEdits,auto",
            "default",
            "https://api.example.test",
            "acceptEdits",
        ),
        ("codex", CODEX_MODES, "read-only", None, "agent"),
        ("antigravity", "default,accept-edits,auto", "default", None, "accept-edits"),
    ],
)
def test_auto_chooses_the_reviewer_or_the_mode_it_had_before(
    tmp_path: Path,
    harness: str,
    modes: str,
    current: str,
    endpoint: str | None,
    expected: str,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness=harness,
                permission_mode="auto",
                endpoint=endpoint,
                env={"FAKE_ACP_MODES": modes, "FAKE_ACP_CURRENT_MODE": current},
            )
        )
        await session.close()

    run(scenario())
    calls = [call["modeId"] for call in params_for(log, "session/set_mode")]
    assert calls == [expected]


def test_opencode_auto_keeps_its_own_mode_and_never_asks_for_a_reviewer(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="opencode",
                permission_mode="auto",
                env={"FAKE_ACP_MODES": "build,plan", "FAKE_ACP_CURRENT_MODE": "build"},
            )
        )
        await session.close()

    run(scenario())
    assert "session/set_mode" not in methods(log)


def test_reviewed_follows_the_agents_mode_updates(tmp_path: Path) -> None:
    async def scenario() -> list[bool]:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                harness="claude",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODES": "default,acceptEdits,auto",
                    "FAKE_ACP_CURRENT_MODE": "default",
                },
            )
        )
        try:
            seen = [session.reviewed]
            await session.send("mode-update:acceptEdits")
            await collect(session)
            seen.append(session.reviewed)
            await session.send("mode-update:auto")
            await collect(session)
            seen.append(session.reviewed)
            return seen
        finally:
            await session.close()

    assert run(scenario()) == [True, False, True]


def test_reviewed_follows_a_config_option_mode_update(tmp_path: Path) -> None:
    async def scenario() -> list[bool]:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                harness="codex",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODES": CODEX_MODES,
                    "FAKE_ACP_CURRENT_MODE": "read-only",
                },
            )
        )
        try:
            seen = [session.reviewed]
            await session.send("config-mode:workspace-write")
            await collect(session)
            seen.append(session.reviewed)
            await session.send("config-mode:agent")
            await collect(session)
            seen.append(session.reviewed)
            return seen
        finally:
            await session.close()

    assert run(scenario()) == [True, False, True]


def test_codex_modes_can_come_only_from_its_mode_config_option(tmp_path: Path) -> None:
    async def scenario() -> list[bool]:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                harness="codex",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODE_OPTION": "1",
                    "FAKE_ACP_MODE_VALUES": CODEX_MODES,
                    "FAKE_ACP_CURRENT_MODE": "read-only",
                },
            )
        )
        try:
            seen = [session.reviewed]
            await session.send("config-mode:workspace-write")
            await collect(session)
            seen.append(session.reviewed)
            return seen
        finally:
            await session.close()

    assert run(scenario()) == [True, False]


def test_an_unset_review_mode_falls_back_to_todays_mode_and_is_not_reviewed(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> bool:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="claude",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODES": "default,acceptEdits,auto",
                    "FAKE_ACP_CURRENT_MODE": "default",
                    "FAKE_ACP_REFUSE_MODE_IDS": "auto",
                },
            )
        )
        try:
            return session.reviewed
        finally:
            await session.close()

    assert run(scenario()) is False
    assert [call["modeId"] for call in params_for(log, "session/set_mode")] == [
        "auto",
        "acceptEdits",
    ]


def test_a_refused_review_mode_on_change_leaves_the_session_unreviewed(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> bool:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="claude",
                permission_mode="default",
                env={
                    "FAKE_ACP_MODES": "default,acceptEdits,auto",
                    "FAKE_ACP_CURRENT_MODE": "default",
                    "FAKE_ACP_REFUSE_MODE_IDS": "auto",
                },
            )
        )
        try:
            await session.set_permission_mode("auto")
            return session.reviewed
        finally:
            await session.close()

    assert run(scenario()) is False
    assert [call["modeId"] for call in params_for(log, "session/set_mode")] == [
        "auto",
        "acceptEdits",
    ]


CLAUDE_MODES = "default,acceptEdits,auto"


def test_a_claude_auto_fallback_while_starting_is_not_reviewed(tmp_path: Path) -> None:
    async def scenario() -> bool:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                harness="claude",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODES": CLAUDE_MODES,
                    "FAKE_ACP_CURRENT_MODE": "default",
                    "FAKE_ACP_AUTO_FALLBACK": "acceptEdits",
                },
            )
        )
        try:
            return session.reviewed
        finally:
            await session.close()

    assert run(scenario()) is False


def test_a_claude_auto_fallback_while_changing_to_auto_is_not_reviewed(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> bool:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="claude",
                permission_mode="default",
                env={
                    "FAKE_ACP_MODES": CLAUDE_MODES,
                    "FAKE_ACP_CURRENT_MODE": "default",
                    "FAKE_ACP_AUTO_FALLBACK": "acceptEdits",
                },
            )
        )
        try:
            await session.set_permission_mode("auto")
            return session.reviewed
        finally:
            await session.close()

    assert run(scenario()) is False


def test_after_a_claude_auto_fallback_switching_to_default_really_sets_default(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="claude",
                permission_mode="default",
                env={
                    "FAKE_ACP_MODES": CLAUDE_MODES,
                    "FAKE_ACP_CURRENT_MODE": "default",
                    "FAKE_ACP_AUTO_FALLBACK": "acceptEdits",
                },
            )
        )
        try:
            await session.set_permission_mode("auto")
            await session.set_permission_mode("default")
        finally:
            await session.close()

    run(scenario())
    calls = [call["modeId"] for call in params_for(log, "session/set_mode")]
    assert calls == ["auto", "default"]


def test_a_mode_config_option_response_wins_over_the_requested_value(tmp_path: Path) -> None:
    mode_option = {
        "id": "mode",
        "name": "Mode",
        "category": "mode",
        "type": "select",
        "currentValue": "plan",
        "options": [
            {"value": "build", "name": "Build"},
            {"value": "plan", "name": "Plan"},
            {"value": "workspace-write", "name": "Workspace write"},
        ],
    }
    calls: list[dict[str, Any]] = []

    async def request(method: str, params: dict[str, Any]) -> dict[str, Any]:
        calls.append(params)
        return {
            "configOptions": [
                {
                    **mode_option,
                    "currentValue": "build",
                }
            ]
        }

    async def warn(_title: str, _description: str) -> None:
        return None

    async def scenario() -> str | None:
        config = EngineConfig(cwd=tmp_path, model="", permission_mode="default")
        settings = AcpSettings(
            config,
            GenericProfile(),
            request=request,
            warn=warn,
            label="agent",
        )
        settings.bind("s1", {"configOptions": [mode_option]})
        option = settings._find_mode_option()
        assert option is not None
        await settings._set_option(option, "workspace-write", name="mode")
        return settings.modes.get("currentModeId") if settings.modes else None

    assert run(scenario()) == "build"
    assert calls == [
        {
            "sessionId": "s1",
            "configId": "mode",
            "value": "workspace-write",
        }
    ]


def test_reviewed_falls_when_a_model_change_turns_the_reviewer_off(tmp_path: Path) -> None:
    async def scenario() -> list[bool]:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                model="fake-model-2",
                harness="claude",
                permission_mode="auto",
                env={
                    "FAKE_ACP_MODES": "default,acceptEdits,auto",
                    "FAKE_ACP_CURRENT_MODE": "default",
                },
            )
        )
        try:
            seen = [session.reviewed]
            await session.send("model-change:acceptEdits")
            messages = await collect(session)
            seen.append(session.reviewed)
            assert any(update["sessionUpdate"] == "notice" for update in updates(messages))
            return seen
        finally:
            await session.close()

    assert run(scenario()) == [True, False]


def test_reviewed_follows_a_resume(tmp_path: Path) -> None:
    async def scenario() -> bool:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                harness="claude",
                permission_mode="auto",
                resume="fake-acp-session",
                env={
                    "FAKE_ACP_RESUME": "1",
                    "FAKE_ACP_MODES": "default,acceptEdits,auto",
                    "FAKE_ACP_CURRENT_MODE": "default",
                },
            )
        )
        try:
            return session.reviewed
        finally:
            await session.close()

    assert run(scenario()) is True


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("default", "read-only"),
        ("acceptEdits", "workspace-write"),
    ],
)
def test_codex_never_stays_in_its_reviewer_mode_for_ask_or_accept_edits(
    tmp_path: Path, mode: str, expected: str
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="codex",
                permission_mode=mode,
                env={"FAKE_ACP_MODES": CODEX_MODES, "FAKE_ACP_CURRENT_MODE": "agent"},
            )
        )
        await session.set_permission_mode(mode)
        await session.close()

    run(scenario())
    calls = [call["modeId"] for call in params_for(log, "session/set_mode")]
    assert calls and set(calls) == {expected}
    assert "agent-full-access" not in calls


def test_codex_resume_and_a_mode_change_leave_its_reviewer_mode(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                harness="codex",
                permission_mode="default",
                resume="fake-acp-session",
                env={
                    "FAKE_ACP_RESUME": "1",
                    "FAKE_ACP_MODES": CODEX_MODES,
                    "FAKE_ACP_CURRENT_MODE": "agent",
                },
            )
        )
        await session.set_permission_mode("acceptEdits")
        await session.set_permission_mode("default")
        await session.close()

    run(scenario())
    calls = [call["modeId"] for call in params_for(log, "session/set_mode")]
    assert calls == ["read-only", "workspace-write", "read-only"]


def test_a_session_without_tools_sets_read_only_before_the_first_message(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={"FAKE_ACP_MODES": "build,read-only", "FAKE_ACP_CURRENT_MODE": "build"},
                no_tools=True,
            )
        )
        try:
            await session.send("hello")
            await collect(session)
        finally:
            await session.close()

    run(scenario())
    order = methods(log)
    assert order.index("session/set_mode") < order.index("session/prompt")
    assert params_for(log, "session/set_mode")[0]["modeId"] == "read-only"


@pytest.mark.parametrize(
    ("modes", "expected"),
    [
        ("build,plan", "plan"),
        ("build,read-only,plan", "read-only"),
        ("build,read-only", "read-only"),
    ],
)
def test_a_session_without_tools_uses_plan_when_read_only_is_missing(
    tmp_path: Path, modes: str, expected: str
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={"FAKE_ACP_MODES": modes, "FAKE_ACP_CURRENT_MODE": "build"},
                no_tools=True,
            )
        )
        await session.close()

    run(scenario())
    assert params_for(log, "session/set_mode")[0]["modeId"] == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ("build,plan", "plan"),
        ("build,read-only,plan", "read-only"),
        ("build,read-only", "read-only"),
    ],
)
def test_a_session_without_tools_finds_the_mode_in_the_config_option(
    tmp_path: Path, values: str, expected: str
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={
                    "FAKE_ACP_MODE_OPTION": "1",
                    "FAKE_ACP_MODE_VALUES": values,
                    "FAKE_ACP_CURRENT_MODE": "build",
                },
                no_tools=True,
            )
        )
        await session.close()

    run(scenario())
    calls = params_for(log, "session/set_config_option")
    assert calls[0]["configId"] == "mode"
    assert calls[0]["value"] == expected
    assert "session/set_mode" not in methods(log)


@pytest.mark.parametrize(
    "env",
    [
        {"FAKE_ACP_MODES": "build", "FAKE_ACP_CURRENT_MODE": "build"},
        {
            "FAKE_ACP_MODE_OPTION": "1",
            "FAKE_ACP_MODE_VALUES": "build",
            "FAKE_ACP_CURRENT_MODE": "build",
        },
    ],
)
def test_a_session_without_tools_and_no_read_only_mode_does_not_start(
    tmp_path: Path, env: dict[str, str]
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        await acp_engine().start(make_config(tmp_path, log=log, env=env, no_tools=True))

    with pytest.raises(AcpStartError) as caught:
        run(scenario())
    assert str(caught.value) == (
        "fake has no read-only mode, so it cannot write the memory notes: "
        "choose another agent in Settings > Memory"
    )
    assert "session/prompt" not in methods(log)


@pytest.mark.parametrize(
    "env",
    [
        {"FAKE_ACP_MODES": "build,read-only", "FAKE_ACP_CURRENT_MODE": "build"},
        {
            "FAKE_ACP_MODE_OPTION": "1",
            "FAKE_ACP_MODE_VALUES": "build,read-only",
            "FAKE_ACP_CURRENT_MODE": "build",
        },
    ],
)
def test_a_session_without_tools_does_not_start_when_the_mode_is_refused(
    tmp_path: Path, env: dict[str, str]
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={**env, "FAKE_ACP_REFUSE_MODE": "1"},
                no_tools=True,
            )
        )

    with pytest.raises(AcpStartError):
        run(scenario())
    assert "session/prompt" not in methods(log)


@pytest.mark.parametrize(
    "env",
    [
        {"FAKE_ACP_MODES": "build,read-only,plan", "FAKE_ACP_CURRENT_MODE": "build"},
        {
            "FAKE_ACP_MODE_OPTION": "1",
            "FAKE_ACP_MODE_VALUES": "build,read-only,plan",
            "FAKE_ACP_CURRENT_MODE": "build",
        },
    ],
)
def test_a_normal_session_never_ends_in_read_only_or_plan(
    tmp_path: Path, env: dict[str, str]
) -> None:
    log = tmp_path / "fake.log"

    async def scenario() -> None:
        session = await acp_engine().start(
            make_config(tmp_path, log=log, env=env, permission_mode="default")
        )
        await session.close()

    run(scenario())
    assert "session/set_mode" not in methods(log)
    calls = [
        call
        for call in params_for(log, "session/set_config_option")
        if call.get("configId") == "mode"
    ]
    assert calls == []


def test_initialize_advertises_no_fs_no_terminal_and_notices(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        await session.close()

    run(scenario())
    params = params_for(log, "initialize")[0]
    assert params["protocolVersion"] == 1
    capabilities = params["clientCapabilities"]
    assert capabilities["fs"] == {"readTextFile": False, "writeTextFile": False}
    assert capabilities["terminal"] is False
    assert capabilities["session"]["notices"] == {}
    assert capabilities["elicitation"] is None


def test_a_model_the_agent_does_not_offer_fails(tmp_path: Path) -> None:
    async def scenario():
        await acp_engine().start(make_config(tmp_path, model="not-a-model"))

    with pytest.raises(AcpStartError, match="not offered"):
        run(scenario())


def test_an_extra_option_the_agent_does_not_advertise_fails(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                env={"FAKE_ACP_NO_EFFORT": "1"},
                config_options={"thought_level": "high"},
            )
        )

    with pytest.raises(AcpStartError, match="no config option"):
        run(scenario())
    assert "session/prompt" not in methods(log)


def test_authentication_required_is_a_readable_failure(tmp_path: Path) -> None:
    async def scenario():
        await acp_engine().start(make_config(tmp_path, env={"FAKE_ACP_AUTH": "1"}))

    with pytest.raises(AcpStartError, match="sign-in"):
        run(scenario())


def test_a_prompt_streams_the_frames_unchanged_and_ends_the_turn(
    tmp_path: Path, acp_schema: dict
) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        try:
            await session.send("hello")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    kinds = [update["sessionUpdate"] for update in updates(messages)]
    assert kinds == [
        "tool_call",
        "agent_message_chunk",
        "tool_call_update",
        "plan",
        "usage_update",
        "notice",
    ]
    assert all(message["source"] == "acp" for message in messages)
    turn = [message for message in messages if message["type"] == "turn_end"][0]
    assert turn["turn"] == {"stopReason": "end_turn", "is_error": False, "text": None}
    check = _validator(acp_schema, "SessionUpdate")
    for update in updates(messages):
        check.validate(update)


def test_the_prompt_sent_to_the_agent_is_logged_with_its_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.core import logs

    caplog.set_level(logs.AI_SUPP, logger="chassis")
    logs.configure("ai_supp")
    text = "[message from orchestrator · channel C-1]\n\nplease run the tests"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path))
        try:
            await session.send(text)
            await collect(session)
        finally:
            await session.close()

    try:
        run(scenario())
    finally:
        logs.configure("info")

    lines = [r.getMessage() for r in caplog.records if getattr(r, "event", "") == "prompt.sent"]
    assert lines
    assert f"chars={len(text)}" in lines[-1]
    assert "please run the tests" in lines[-1]


def _validator(schema: dict, name: str):
    from jsonschema import Draft202012Validator

    root = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{name}"}
    return Draft202012Validator(root)


@pytest.mark.parametrize(
    ("stop_reason", "is_error"),
    [
        ("end_turn", False),
        ("cancelled", False),
        ("max_tokens", True),
        ("max_turn_requests", True),
        ("refusal", True),
    ],
)
def test_stop_reasons_are_flagged_as_errors_like_the_claude_translator(
    tmp_path: Path, stop_reason: str, is_error: bool
) -> None:
    async def scenario():
        session = await acp_engine().start(make_config(tmp_path))
        try:
            await session.send(f"stop:{stop_reason}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    turn = [message for message in messages if message["type"] == "turn_end"][0]
    assert turn["turn"]["stopReason"] == stop_reason
    assert turn["turn"]["is_error"] is is_error


def test_a_failed_prompt_ends_the_turn_not_the_session(tmp_path: Path) -> None:
    async def scenario():
        session = await acp_engine().start(make_config(tmp_path))
        try:
            await session.send("error:You've hit your 5-hour limit")
            first = await collect(session)
            await session.send("hello")  # the agent is still there: the next turn works
            return first, await collect(session)
        finally:
            await session.close()

    first, second = run(scenario())
    turn = [message for message in first if message["type"] == "turn_end"][0]["turn"]
    assert turn == {
        "stopReason": "refusal",
        "is_error": True,
        "text": "You've hit your 5-hour limit",
    }
    assert [
        message["turn"]["stopReason"] for message in second if message["type"] == "turn_end"
    ] == ["end_turn"]


def test_a_resumed_session_warns_about_an_unadvertised_option(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                resume="fake-acp-session",
                env={"FAKE_ACP_RESUME": "1", "FAKE_ACP_NO_EFFORT": "1"},
                config_options={"thought_level": "high"},
            )
        )
        try:
            notices = await drain(session)
            await session.send("hello")
            await collect(session)
            return notices
        finally:
            await session.close()

    notices = run(scenario())
    warnings = [
        message["update"]
        for message in notices
        if message.get("type") == "update"
        and (message.get("update") or {}).get("sessionUpdate") == "notice"
    ]
    assert warnings[0]["severity"] == "warning"
    assert "thought_level" in warnings[0]["title"]
    assert "thought_level" in warnings[0]["description"]
    assert "session/set_config_option" not in methods(log)


def test_a_resumed_session_warns_about_a_model_the_agent_does_not_offer(
    tmp_path: Path,
) -> None:
    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                resume="fake-acp-session",
                env={"FAKE_ACP_RESUME": "1", "FAKE_ACP_NO_MODEL": "1"},
                model="fake-model-1",
            )
        )
        try:
            return await drain(session)
        finally:
            await session.close()

    notices = run(scenario())
    warnings = [
        message["update"]
        for message in notices
        if (message.get("update") or {}).get("sessionUpdate") == "notice"
    ]
    assert warnings[0]["severity"] == "warning"
    assert "model" in warnings[0]["title"]


def test_opencode_gets_the_inline_permission_policy(tmp_path: Path) -> None:
    async def scenario(agent: str, env: dict[str, str] | None = None):
        session = await acp_engine().start(
            make_config(tmp_path, harness=agent, env=env, permission_mode="default")
        )
        try:
            await session.send("config-env")
            messages = await collect(session)
        finally:
            await session.close()
        texts = [
            update["content"]["text"]
            for update in updates(messages)
            if update["sessionUpdate"] == "agent_message_chunk"
        ]
        return texts[-1]

    policy = json.loads(run(scenario("opencode")).removeprefix("policy="))
    assert policy["permission"]["edit"] == "ask"
    assert policy["permission"]["bash"] == "ask"
    assert "read" not in policy["permission"]

    merged = json.loads(
        run(
            scenario(
                "opencode",
                env={
                    "OPENCODE_CONFIG_CONTENT": json.dumps(
                        {"model": "anthropic/x", "permission": {"edit": "allow"}}
                    )
                },
            )
        ).removeprefix("policy=")
    )
    assert merged["model"] == "anthropic/x"
    assert merged["permission"]["edit"] == "ask"

    # A non-OpenCode agent never gets the variable.
    assert run(scenario("fake")) == "policy="


def test_opencode_does_not_load_the_project_copy_of_the_tools(tmp_path: Path) -> None:
    async def scenario() -> str:
        config = make_config(tmp_path, harness="opencode", disabled_mcp=("chassis-mem",))
        session = await acp_engine().start(config)
        try:
            await session.send("config-env")
            messages = await collect(session)
        finally:
            await session.close()
        return [
            update["content"]["text"]
            for update in updates(messages)
            if update["sessionUpdate"] == "agent_message_chunk"
        ][-1]

    policy = json.loads(run(scenario()).removeprefix("policy="))
    assert policy["mcp"]["chassis-mem"]["enabled"] is False


def test_effort_is_applied_after_the_model_that_advertises_it(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                model="fake-model-2",
                env={"FAKE_ACP_EFFORT_ON_MODEL": "1"},
                config_options={"effort": "high"},
            )
        )
        try:
            return session.applied_options
        finally:
            await session.close()

    applied = run(scenario())
    calls = params_for(log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model", "effort"]
    assert calls[1]["value"] == "high"
    assert applied == {"effort": "high"}


def test_effort_can_be_named_by_its_category(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                model="fake-model-2",
                env={"FAKE_ACP_NO_EFFORT": "1", "FAKE_ACP_EFFORT_ON_MODEL": "1"},
                config_options={"thought_level": "low"},
            )
        )
        try:
            return session.applied_options
        finally:
            await session.close()

    applied = run(scenario())
    calls = params_for(log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model", "effort"]
    assert calls[1]["value"] == "low"
    assert applied["effort"] == "low"


def test_permission_answers_with_the_chosen_offered_option(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    seen: list[PermissionRequest] = []

    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="opt-always")

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        session.set_permission_handler(handler)
        try:
            await session.send("permission")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert len(seen) == 1
    request = seen[0]
    assert request.tool_name == "bash"
    assert request.tool_input == {"command": "pytest -q"}
    assert request.tool_use_id == "call-perm"
    assert [option["optionId"] for option in request.options] == [
        "opt-allow",
        "opt-always",
        "opt-reject",
    ]
    answer = [
        entry
        for entry in records(log)
        if entry.get("client_response") == "session/request_permission"
    ][0]
    assert answer["result"]["outcome"] == {"outcome": "selected", "optionId": "opt-always"}
    result_text = [
        update for update in updates(messages) if update["sessionUpdate"] == "tool_call_update"
    ][-1]["content"][0]["content"]["text"]
    assert '"optionId": "opt-always"' in result_text


def test_a_denied_permission_uses_the_offered_reject(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def handler(_request: PermissionRequest) -> PermissionDecision:
        return PermissionDecision(behavior="deny", message="no")

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        session.set_permission_handler(handler)
        try:
            await session.send("permission")
            return await collect(session)
        finally:
            await session.close()

    run(scenario())
    answer = [
        entry
        for entry in records(log)
        if entry.get("client_response") == "session/request_permission"
    ][0]
    assert answer["result"]["outcome"] == {"outcome": "selected", "optionId": "opt-reject"}


def test_permission_without_a_handler_is_cancelled(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        try:
            await session.send("permission")
            return await collect(session)
        finally:
            await session.close()

    run(scenario())
    answer = [
        entry
        for entry in records(log)
        if entry.get("client_response") == "session/request_permission"
    ][0]
    assert answer["result"]["outcome"] == {"outcome": "cancelled"}


def test_cancel_ends_the_turn_with_cancelled(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        try:
            await session.send("cancel")
            await asyncio.sleep(0.2)
            await session.interrupt()
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    turn = [message for message in messages if message["type"] == "turn_end"][0]
    assert turn["turn"]["stopReason"] == "cancelled"
    assert "session/cancel" in methods(log)


def test_a_silent_agent_is_stopped_after_the_grace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("chassis.engines.acp.CANCEL_GRACE_S", 0.3)
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        try:
            await session.send("slow-cancel")
            await asyncio.sleep(0.2)
            await session.interrupt()
            return await collect(session)
        finally:
            await session.close()

    with pytest.raises(AcpProtocolError, match="did not answer session/cancel"):
        run(scenario())


def test_load_suppresses_the_replayed_history(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                resume="fake-acp-session",
                env={"FAKE_ACP_LOAD": "1"},
            )
        )
        try:
            await session.send("hello")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    texts = [
        update["content"]["text"]
        for update in updates(messages)
        if update["sessionUpdate"] == "agent_message_chunk"
    ]
    assert "replayed one" not in texts
    assert "replayed two" not in texts
    assert "hello from the fake agent" in texts
    assert "session/load" in methods(log)
    assert "session/resume" not in methods(log)


def test_resume_uses_session_resume_when_advertised(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                resume="fake-acp-session",
                env={"FAKE_ACP_RESUME": "1"},
            )
        )
        await session.close()

    run(scenario())
    assert "session/resume" in methods(log)
    assert "session/load" not in methods(log)


def test_forking_is_refused_when_the_agent_cannot(tmp_path: Path) -> None:
    async def scenario():
        await acp_engine().start(make_config(tmp_path, resume="fake-acp-session", fork=True))

    with pytest.raises(AcpStartError, match="fork"):
        run(scenario())


def test_forking_uses_session_fork_when_advertised(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                resume="fake-acp-session",
                fork=True,
                env={"FAKE_ACP_FORK": "1"},
            )
        )
        found = session.session_id
        await session.close()
        return found

    assert run(scenario()) == "fake-forked-session"
    assert "session/fork" in methods(log)
    assert "session/new" not in methods(log)


def test_fs_terminal_and_elicitation_are_refused(tmp_path: Path) -> None:
    async def scenario():
        session = await acp_engine().start(make_config(tmp_path))
        try:
            await session.send("fs")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    texts = [
        update["content"]["text"]
        for update in updates(messages)
        if update["sessionUpdate"] == "agent_message_chunk"
    ]
    assert texts == ["fs=-32601 terminal=-32601 elicitation=decline"]


def test_the_agent_environment_carries_the_secret_and_errors_redact_it(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                secrets=(SECRET,),
                env={"FAKE_ACP_KEY": SECRET},
            )
        )
        try:
            await session.send("env")
            messages = await collect(session)
            await session.send("explode")
            with pytest.raises(AcpProtocolError):
                await collect(session)
            return messages
        finally:
            await session.close()

    messages = run(scenario())
    texts = [
        update["content"]["text"]
        for update in updates(messages)
        if update["sessionUpdate"] == "agent_message_chunk"
    ]
    assert texts == [f"key={SECRET}"]  # the child received the environment value

    async def exploded():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=tmp_path / "explode.log",
                secrets=(SECRET,),
                env={"FAKE_ACP_KEY": SECRET},
            )
        )
        try:
            await session.send("explode")
            await collect(session)
        finally:
            await session.close()

    with pytest.raises(AcpProtocolError) as error:
        run(exploded())
    message = str(error.value)
    assert SECRET not in message
    assert "***" in message
    assert "stderr tail" in message


def test_mcp_servers_travel_as_acp_stdio_and_the_sdk_server_is_skipped(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"

    async def scenario():
        session = await acp_engine().start(
            make_config(
                tmp_path,
                log=log,
                mcp_servers={
                    "chassis-mem": {
                        "type": "stdio",
                        "command": "/usr/bin/python3",
                        "args": ["-m", "chassis.cli", "mem", "mcp"],
                        "env": {"CHASSIS_SESSION_ID": "S-1"},
                    },
                    "chassis": {"type": "sdk", "name": "chassis", "instance": object()},
                },
            )
        )
        await session.close()

    run(scenario())
    servers = params_for(log, "session/new")[0]["mcpServers"]
    assert servers == [
        {
            "name": "chassis-mem",
            "command": "/usr/bin/python3",
            "args": ["-m", "chassis.cli", "mem", "mcp"],
            "env": [{"name": "CHASSIS_SESSION_ID", "value": "S-1"}],
        }
    ]


def test_the_command_and_args_never_contain_the_secret(tmp_path: Path) -> None:
    config = make_config(
        tmp_path,
        secrets=(SECRET,),
        env={"FAKE_ACP_KEY": SECRET},
    )
    assert SECRET not in (config.executable or "")
    assert all(SECRET not in arg for arg in config.args)
    assert SECRET not in os.environ.get("CHASSIS_FAKE_ACP_LOG", "")
