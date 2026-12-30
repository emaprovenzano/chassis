"""``SessionCapabilities`` parsed from the agent's ``initialize`` answer and ``session/new``."""

from __future__ import annotations

from chassis.engines.base import SessionCapabilities


def test_nothing_advertised_is_all_off() -> None:
    assert SessionCapabilities.parse(None) == SessionCapabilities()
    assert SessionCapabilities.parse({"agentCapabilities": 1}) == SessionCapabilities()


def test_a_full_advertisement() -> None:
    caps = SessionCapabilities.parse(
        {
            "loadSession": True,
            "sessionCapabilities": {"fork": {}, "resume": {}, "list": {}, "systemPrompt": {}},
            "mcpCapabilities": {"http": True},
            "_meta": {"claudeCode": {"promptQueueing": True}},
        },
        {"availableModes": [{"id": "default"}, {"id": "plan"}, {"name": "no id"}]},
    )

    assert caps == SessionCapabilities(
        fork=True,
        resume=True,
        load=True,
        list_sessions=True,
        system_prompt=True,
        mcp_http=True,
        modes=("default", "plan"),
        prompt_queueing=True,
    )


def test_only_what_is_named_counts() -> None:
    caps = SessionCapabilities.parse(
        {"sessionCapabilities": {"resume": {}}, "mcpCapabilities": {"http": False}}
    )

    assert caps.resume and not caps.fork and not caps.mcp_http and not caps.load


def test_prompt_image_comes_only_from_prompt_capabilities_image_true() -> None:
    assert SessionCapabilities.parse({"promptCapabilities": {"image": True}}).prompt_image
    assert not SessionCapabilities.parse({"promptCapabilities": {"image": False}}).prompt_image
    assert not SessionCapabilities.parse({"promptCapabilities": {"image": "yes"}}).prompt_image
    assert not SessionCapabilities.parse(None).prompt_image
