"""The ask_user tool: limits, errors, replacement and who may use it."""

from __future__ import annotations

import asyncio
from typing import Any

from test_channels_tools import Env

from chassis.tools.registry import (
    ALWAYS_LOADED,
    HTTP_TOOL_NAMES,
    QUESTION_TOOLS,
    Tools,
    memory_context,
    merge,
    tools_for,
)


def context(env: Env, session_id: str, kind: str) -> Any:
    return merge(
        memory_context(env.meta, root=env.root, session_id=session_id, kind=kind),
        channels=env.service,
    )


def question(**overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "question": "Which colour should I use?",
        "header": "Colour",
        "options": [
            {"label": "Blue", "description": "Calm and familiar"},
            {"label": "Amber"},
        ],
    }
    item.update(overrides)
    return item


def test_ask_user_is_a_chassis_tool_for_both_kinds_and_always_loaded() -> None:
    assert set(QUESTION_TOOLS) == {"ask_user"}
    assert "ask_user" in HTTP_TOOL_NAMES
    assert "ask_user" in ALWAYS_LOADED


def test_ask_user_registers_for_lead_and_worker(tmp_path: Any) -> None:
    env = Env(tmp_path)
    lead = context(env, "S-1", "reasoning")
    worker = context(env, "W-1", "worker")
    assert "ask_user" in tools_for(lead)
    assert "ask_user" in tools_for(worker)


def test_ask_user_returns_at_once_and_records_the_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = await env.session("reasoning")
        tools = Tools(context(env, session_id, "reasoning"))
        before = asyncio.get_running_loop().time()
        outcome = await tools.ask_user([question()])
        assert asyncio.get_running_loop().time() - before < 0.5
        assert outcome.is_error is False
        assert outcome.payload == {
            "status": "asked",
            "next": "End your turn now. The answer is the user's next message.",
        }
        session = env.manager.get(session_id)
        assert session.question is not None
        stored = session.question.questions[0]
        assert stored.question == "Which colour should I use?"
        assert stored.header == "Colour"
        assert stored.multiple is False
        assert [(o.label, o.description) for o in stored.options] == [
            ("Blue", "Calm and familiar"),
            ("Amber", None),
        ]
        assert session.is_busy() is False

    asyncio.run(scenario())


def test_ask_user_turns_control_sequences_into_one_space_and_trims(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = await env.session("reasoning")
        tools = Tools(context(env, session_id, "reasoning"))
        outcome = await tools.ask_user(
            [
                question(
                    question="  First line\n\n\tsecond\x07line  ",
                    header="\t Colour \n",
                    options=[
                        {"label": "Bl\x08\tue", "description": "Cal\x1b\nm"},
                        {"label": "Amber"},
                    ],
                )
            ]
        )
        assert outcome.is_error is False
        stored = env.manager.get(session_id).question
        assert stored is not None
        item = stored.questions[0]
        assert item.question == "First line second line"
        assert item.header == "Colour"
        assert item.options[0].label == "Bl ue"
        assert item.options[0].description == "Cal m"

        at_limit = await tools.ask_user(
            [
                question(
                    question="\n" + "x" * 500 + "\n",
                    options=[{"label": "A"}, {"label": "B"}],
                )
            ]
        )
        assert at_limit.is_error is False
        stored = env.manager.get(session_id).question
        assert stored is not None
        assert len(stored.questions[0].question) == 500

    asyncio.run(scenario())


def test_a_second_call_replaces_the_first_question(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = await env.session("reasoning")
        tools = Tools(context(env, session_id, "reasoning"))
        await tools.ask_user([question()])
        first = env.manager.get(session_id).question
        assert first is not None
        second = question(question="Which size?", header="Size")
        await tools.ask_user([second])
        replaced = env.manager.get(session_id).question
        assert replaced is not None
        assert replaced.id != first.id
        assert replaced.questions[0].question == "Which size?"

    asyncio.run(scenario())


def test_invalid_question_shapes_name_the_field(tmp_path: Any) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session_id = await env.session("reasoning")
        tools = Tools(context(env, session_id, "reasoning"))
        cases: list[tuple[Any, str]] = [
            ("not a list", "questions"),
            ([], "questions"),
            ([question()] * 5, "questions"),
            ([question(question="")], "question"),
            ([question(question="\n\t  \n")], "question"),
            ([question(question="x" * 501)], "question"),
            ([question(header="\t")], "header"),
            ([question(options=[{"label": " \n "}, {"label": "B"}])], "label"),
            ([question(question=123)], "question"),
            ([question(header="x" * 25)], "header"),
            ([question(options=[])], "options"),
            ([question(options=[{"label": "A"}])], "options"),
            (
                [question(options=[{"label": f"o{n}"} for n in range(7)])],
                "options",
            ),
            (
                [
                    question(
                        options=[
                            {"label": "Same"},
                            {"label": "Same"},
                        ]
                    )
                ],
                "label",
            ),
            ([question(options=[{"label": ""}, {"label": "B"}])], "label"),
            ([question(options=[{"label": "A" * 81}, {"label": "B"}])], "label"),
            (
                [
                    question(
                        options=[
                            {"label": "A", "description": "d" * 201},
                            {"label": "B"},
                        ]
                    )
                ],
                "description",
            ),
            ([question(multiple="yes")], "multiple"),
            ([question(), "bad"], "questions"),
        ]
        for raw, field in cases:
            outcome = await tools.ask_user(raw)
            assert outcome.is_error is True, raw
            message = str(outcome.payload["error"])
            assert field in message, (raw, message)

    asyncio.run(scenario())


def test_a_worker_with_a_lead_is_refused_and_a_standalone_worker_is_accepted(
    tmp_path: Any,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        lead = await env.session("reasoning")
        owned = await env.session("worker")
        standalone = await env.session("worker")
        await env.service.send_message(lead, owned, "do the job")

        refused = await Tools(context(env, owned, "worker")).ask_user([question()])
        assert refused.is_error is True
        assert "send_message" in refused.payload["error"]
        assert env.manager.get(owned).question is None

        accepted = await Tools(context(env, standalone, "worker")).ask_user([question()])
        assert accepted.is_error is False
        assert env.manager.get(standalone).question is not None

        lead_ask = await Tools(context(env, lead, "reasoning")).ask_user([question()])
        assert lead_ask.is_error is False

    asyncio.run(scenario())
