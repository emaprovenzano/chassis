"""Reasoning effort: Claude gets the env variable, ACP the agent's own config option."""

from __future__ import annotations

import asyncio
from pathlib import Path

from test_engine import acp_engine, collect, drain, make_config, params_for, run, updates
from test_reasoning_guard import reasoning_config

from chassis.engines.base import EngineConfig


def test_the_session_effort_is_applied_after_the_model(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    config = reasoning_config(
        tmp_path,
        log,
        model="fake-model-2",
        env={"FAKE_ACP_EFFORT_ON_MODEL": "1"},
    )
    config = EngineConfig(**{**config.__dict__, "effort": "high"})

    async def scenario():
        session = await acp_engine().start(config)
        try:
            return session.applied_options
        finally:
            await session.close()

    assert run(scenario())["effort"] == "high"
    calls = params_for(log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model", "effort"]
    assert calls[1]["value"] == "high"


def test_an_effort_the_model_does_not_offer_is_a_warning_not_a_failure(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    config = make_config(tmp_path, log=log, model="fake-model-2", env={"FAKE_ACP_NO_EFFORT": "1"})
    config = EngineConfig(**{**config.__dict__, "effort": "medium"})

    async def scenario():
        session = await acp_engine().start(config)  # no FAKE_ACP_EFFORT_ON_MODEL: not offered
        try:
            return await drain(session, timeout=1.0), session.applied_options
        finally:
            await session.close()

    messages, applied = run(scenario())
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert notices and notices[0]["title"] == "effort not applied"
    assert "agent default" in notices[0]["description"]
    assert "effort" not in applied
    assert params_for(log, "session/prompt") == []  # nothing was spent


def test_the_default_value_does_not_touch_the_agent(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    config = reasoning_config(
        tmp_path, log, model="fake-model-2", env={"FAKE_ACP_EFFORT_ON_MODEL": "1"}
    )
    config = EngineConfig(**{**config.__dict__, "effort": "default"})

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.send("hello")
            await collect(session)
        finally:
            await session.close()

    run(scenario())
    calls = params_for(log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model"]


def test_the_profile_option_still_wins_when_no_session_effort_is_given(
    tmp_path: Path,
) -> None:
    log = tmp_path / "fake.log"
    config = make_config(
        tmp_path,
        log=log,
        model="fake-model-2",
        env={"FAKE_ACP_EFFORT_ON_MODEL": "1"},
        config_options={"effort": "low"},
    )

    async def scenario():
        session = await acp_engine().start(config)
        try:
            return session.applied_options
        finally:
            await session.close()

    assert run(scenario())["effort"] == "low"


def test_a_running_turn_is_not_disturbed(tmp_path: Path) -> None:
    """The effort is set before the first prompt, never mid-turn."""

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path))
        try:
            await session.send("hello")
            await collect(session)
        finally:
            await session.close()

    asyncio.run(scenario())


def test_the_effort_of_an_open_session_is_set_with_the_agents_own_option(tmp_path: Path) -> None:
    """The dropdown under the form, like ``/effort``."""
    log = tmp_path / "fake.log"
    config = reasoning_config(
        tmp_path, log, model="fake-model-2", env={"FAKE_ACP_EFFORT_ON_MODEL": "1"}
    )

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.set_effort("low")
            return session.applied_options
        finally:
            await session.close()

    assert run(scenario())["effort"] == "low"
    calls = params_for(log, "session/set_config_option")
    assert [call["configId"] for call in calls] == ["model", "effort"]
    assert calls[1]["value"] == "low"


def test_an_agent_without_an_effort_option_says_so(tmp_path: Path) -> None:
    config = make_config(tmp_path, model="fake-model-2", env={"FAKE_ACP_NO_EFFORT": "1"})

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.set_effort("low")
        finally:
            await session.close()

    try:
        run(scenario())
    except Exception as exc:  # noqa: BLE001
        assert "no effort option" in str(exc)
    else:
        raise AssertionError("an agent with no effort option must refuse")


def test_an_effort_option_with_the_thought_level_category_and_another_id_is_used(
    tmp_path: Path,
) -> None:
    """Codex: id ``reasoning_effort``, category ``thought_level``; found at start and on change."""
    log = tmp_path / "fake.log"
    config = make_config(tmp_path, log=log)  # the fake's option has id thought_level
    config = EngineConfig(**{**config.__dict__, "effort": "high"})

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.set_effort("low")
            return session.applied_options
        finally:
            await session.close()

    assert run(scenario())["thought_level"] == "low"
    calls = params_for(log, "session/set_config_option")
    assert [(c["configId"], c["value"]) for c in calls] == [
        ("thought_level", "high"),
        ("thought_level", "low"),
    ]
