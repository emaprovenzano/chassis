"""Reasoning on an ACP agent: the write guard, the orchestrator prompt and the notice."""

from __future__ import annotations

from pathlib import Path

from test_engine import (
    acp_engine,
    collect,
    drain,
    make_config,
    params_for,
    records,
    run,
    updates,
)

from chassis.engines.base import EngineConfig, PermissionDecision, PermissionRequest


def reasoning_config(tmp_path: Path, log: Path, **kwargs) -> EngineConfig:
    meta = tmp_path / "demo-notes"
    meta.mkdir(exist_ok=True)
    roots = kwargs.pop("write_roots", (meta, tmp_path / "claude"))
    base = make_config(tmp_path, log=log, **kwargs)
    return EngineConfig(
        **{
            **base.__dict__,
            "write_roots": roots,
            "protected_paths": (meta / "memory", meta / "context"),
            "kind": "reasoning",
        }
    )


def _answer(log: Path) -> dict:
    return [
        entry
        for entry in records(log)
        if entry.get("client_response") == "session/request_permission"
    ][0]


def allow_handler(seen: list[PermissionRequest]):
    async def handler(request: PermissionRequest) -> PermissionDecision:
        seen.append(request)
        return PermissionDecision(behavior="allow", option_id="opt-allow")

    return handler


def test_a_write_outside_the_roots_reaches_the_user_as_an_approval(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    meta = tmp_path / "demo-notes"
    code = tmp_path / "demo-api" / "src" / "app.py"
    code.parent.mkdir(parents=True)
    seen: list[PermissionRequest] = []

    async def scenario():
        session = await acp_engine().start(
            reasoning_config(tmp_path, log, write_roots=(meta, meta))
        )
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{code}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert [request.tool_name for request in seen] == ["edit"]  # the user is asked
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert notices == []  # no "write denied"
    assert _answer(log)["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }


def test_a_write_inside_the_meta_dir_is_allowed(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    meta = tmp_path / "demo-notes"
    meta.mkdir()
    note = meta / "specs" / "S-00001.md"
    note.parent.mkdir()
    seen: list[PermissionRequest] = []

    async def scenario():
        session = await acp_engine().start(
            reasoning_config(tmp_path, log, write_roots=(meta, meta))
        )
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{note}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert [request.tool_name for request in seen] == ["edit"]
    assert seen[0].tool_input == {"filePath": str(note)}
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert notices == []
    assert _answer(log)["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "opt-allow",
    }


def test_memory_files_are_refused_even_inside_the_roots(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    meta = tmp_path / "demo-notes"
    memory = meta / "memory"
    memory.mkdir(parents=True)
    seen: list[PermissionRequest] = []

    async def scenario():
        session = await acp_engine().start(
            reasoning_config(tmp_path, log, write_roots=(meta, meta))
        )
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{memory / 'project.md'}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert seen == []
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert "memory tools" in notices[0]["description"]


def test_context_files_are_refused_even_inside_the_roots(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    meta = tmp_path / "demo-notes"
    context = meta / "context"
    context.mkdir(parents=True)
    seen: list[PermissionRequest] = []

    async def scenario():
        session = await acp_engine().start(
            reasoning_config(tmp_path, log, write_roots=(meta, meta))
        )
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{context / 'architecture.md'}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert seen == []
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert "context/" in notices[0]["description"]


def test_a_worker_session_has_no_guard(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    seen: list[PermissionRequest] = []

    async def scenario():
        session = await acp_engine().start(make_config(tmp_path, log=log))
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{tmp_path / 'anywhere.py'}")
            return await collect(session)
        finally:
            await session.close()

    run(scenario())
    assert [request.tool_name for request in seen] == ["edit"]


def test_the_orchestrator_prompt_is_the_first_block_of_the_first_prompt(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"

    # ``reasoning_config`` does not set the prompt; set it for this test:
    config = reasoning_config(tmp_path, log, model="fake-model-1")
    config = EngineConfig(**{**config.__dict__, "system_prompt_append": "You orchestrate."})

    async def run_twice():
        session = await acp_engine().start(config)
        try:
            await session.send("hello")
            await collect(session)
            await session.send("again")
            await collect(session)
        finally:
            await session.close()

    run(run_twice())
    prompts = params_for(log, "session/prompt")
    assert len(prompts) == 2
    first = prompts[0]["prompt"]
    assert first[0]["text"].startswith("<chassis-lead-instructions>")
    assert "You orchestrate." in first[0]["text"]
    assert first[1]["text"] == "hello"
    # once only: the second turn is the user's text alone
    assert prompts[1]["prompt"] == [{"type": "text", "text": "again"}]


def test_a_resumed_reasoning_session_does_not_repeat_the_prompt(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    config = reasoning_config(
        tmp_path, log, resume="fake-acp-session", env={"FAKE_ACP_RESUME": "1"}
    )
    config = EngineConfig(**{**config.__dict__, "system_prompt_append": "You orchestrate."})

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.send("hello")
            await collect(session)
        finally:
            await session.close()

    run(scenario())
    prompts = params_for(log, "session/prompt")
    assert prompts[0]["prompt"] == [{"type": "text", "text": "hello"}]


def test_the_notice_is_only_for_reasoning(tmp_path: Path) -> None:
    """A worker session gets no "chassis tools" notice (it has no orchestrator role)."""

    async def scenario() -> list[dict]:
        session = await acp_engine().start(make_config(tmp_path))
        try:
            return await drain(session)
        finally:
            await session.close()

    assert run(scenario()) == []


def test_a_worker_cannot_edit_memory_files_either(tmp_path: Path) -> None:
    log = tmp_path / "fake.log"
    meta = tmp_path / "demo-notes"
    memory = meta / "memory"
    memory.mkdir(parents=True)
    seen: list[PermissionRequest] = []
    base = make_config(tmp_path, log=log)
    config = EngineConfig(
        **{
            **base.__dict__,
            "kind": "worker",
            "write_roots": None,
            "protected_paths": (memory,),
        }
    )

    async def scenario():
        session = await acp_engine().start(config)
        session.set_permission_handler(allow_handler(seen))
        try:
            await session.send(f"write:{memory / 'project.md'}")
            return await collect(session)
        finally:
            await session.close()

    messages = run(scenario())
    assert seen == []  # no approval card
    notices = [item for item in updates(messages) if item.get("sessionUpdate") == "notice"]
    assert notices and "memory tools" in notices[0]["description"]
