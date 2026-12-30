"""MCP over HTTP: a real MCP client against the loopback endpoint, token rules, tool sets."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx2
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.mcp_http import is_mcp_path
from chassis.tools.registry import ALWAYS_LOADED, memory_context, merge

TOKEN = "ui-token-for-tests"


@dataclass
class Endpoint:
    port: int
    app: object
    root: Path
    meta: Path

    @property
    def mcp(self):
        return self.app.state.mcp  # type: ignore[attr-defined]

    def context(self, session_id: str, kind: str = "reasoning"):
        """A memory context for *session_id*, with the app's services."""
        ctx = memory_context(
            self.meta,
            self.root / "state" / "staging.sqlite",
            self.root,
            session_id=session_id,
            kind=kind,
        )
        return merge(
            ctx,
            channels=self.app.state.channels,  # type: ignore[attr-defined]
            gates=self.app.state.gates if kind == "worker" else None,  # type: ignore[attr-defined]
        )

    def issue(self, session_id: str, kind: str = "reasoning") -> str:
        return self.mcp.register(self.context(session_id, kind))

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp/"


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture()
def endpoint(tmp_path: Path) -> Iterator[Endpoint]:
    root = tmp_path / "project"
    meta = root / "p-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "specs").mkdir()
    (meta / "chassis.toml").write_text(
        'name = "demo"\n\n[project]\nid = "test-mcp-0001"\n', encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "project.md").write_text(
        "---\nname: project\ndescription: test memory\n---\n- a fact [stated]\n",
        encoding="utf-8",
        newline="\n",
    )
    port = _free_port()
    settings = Settings(
        root=root,
        port=port,
        meta_dir=meta,
        state_dir=tmp_path / "state",
        connections_file=tmp_path / "connections.toml",
        token=TOKEN,
    )
    app = create_app(settings)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    try:
        yield Endpoint(port=port, app=app, root=root, meta=meta)
    finally:
        server.should_exit = True
        thread.join(timeout=5)


async def call(url: str, token: str | None, name: str | None = None, arguments: dict | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    client = httpx2.AsyncClient(headers=headers)
    async with (
        client,
        streamable_http_client(url, http_client=client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        tools = [tool.name for tool in (await session.list_tools()).tools]
        if name is None:
            return tools, None
        result = await session.call_tool(name, arguments or {})
        text = result.content[0].text if result.content else ""
        return tools, (result.is_error, text)


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 30))


async def tool_meta(url: str, token: str) -> dict[str, dict | None]:
    headers = {"Authorization": f"Bearer {token}"}
    client = httpx2.AsyncClient(headers=headers)
    async with (
        client,
        streamable_http_client(url, http_client=client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return {tool.name: tool.meta for tool in (await session.list_tools()).tools}


async def tool_schemas(url: str, token: str) -> dict[str, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    client = httpx2.AsyncClient(headers=headers)
    async with (
        client,
        streamable_http_client(url, http_client=client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return {tool.name: tool.input_schema for tool in (await session.list_tools()).tools}


def resolve_schema(node: dict, defs: dict[str, dict]) -> dict:
    seen: set[str] = set()
    while "$ref" in node:
        ref = str(node["$ref"])
        assert ref.startswith("#/$defs/"), ref
        name = ref.removeprefix("#/$defs/")
        assert name in defs, f"unresolved $ref {ref}"
        assert name not in seen, f"cyclic $ref {ref}"
        seen.add(name)
        node = defs[name]
    return node


def refused(url: str, token: str | None) -> bool:
    try:
        run(call(url, token))
    except BaseException:  # noqa: BLE001 - the client wraps the 401 in an ExceptionGroup
        return True
    return False


def test_the_reasoning_session_sees_the_full_tool_set(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1", "reasoning")
    tools, _ = run(call(endpoint.url, token))
    assert "mem_list" in tools and "todo_list" in tools
    assert {
        "list_sessions",
        "list_connections",
        "send_message",
        "close_channel",
        "close_worker",
    } <= set(tools)
    assert "report_done" not in tools
    assert "set_title" in tools
    assert "ask_user" in tools
    assert "list_project_leads" not in tools
    assert len(tools) == 21


def test_a_worker_gets_memory_todo_and_the_channel_tools(endpoint: Endpoint) -> None:
    token = endpoint.issue("W-1", "worker")
    tools, _ = run(call(endpoint.url, token))
    assert set(tools) == {
        "mem_list",
        "mem_read",
        "mem_search",
        "todo_list",
        "list_sessions",
        "list_connections",
        "send_message",
        "close_channel",
        "ask_user",
        "checkpoint",
        "report_done",
    }
    assert "todo_add" not in tools and "close_worker" not in tools
    assert "set_title" not in tools


def test_a_lead_lists_set_title_and_a_worker_does_not(endpoint: Endpoint) -> None:
    lead, _ = run(call(endpoint.url, endpoint.issue("S-1", "reasoning")))
    worker, _ = run(call(endpoint.url, endpoint.issue("W-1", "worker")))
    assert "set_title" in lead
    assert "set_title" not in worker


def test_the_channel_tools_are_callable_over_http(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1", "reasoning")
    tools, _ = run(call(endpoint.url, token))
    assert {
        "list_sessions",
        "list_connections",
        "send_message",
        "close_channel",
    } <= set(tools)

    _, listing = run(call(endpoint.url, token, "list_sessions"))
    assert listing is not None and listing[0] is False and json.loads(listing[1]) == []


def test_the_connections_are_callable_over_http(endpoint: Endpoint) -> None:
    """The agent reads the connection ids through the HTTP server."""
    token = endpoint.issue("S-1", "reasoning")

    _, result = run(call(endpoint.url, token, "list_connections"))

    assert result is not None
    is_error, text = result
    assert is_error is False
    payload = json.loads(text)
    assert set(payload) == {"connections", "yours"}
    assert payload["yours"] is None


def test_the_ask_user_schema_names_every_field_and_optionality_over_http(
    endpoint: Endpoint,
) -> None:
    token = endpoint.issue("S-1", "reasoning")
    schemas = run(tool_schemas(endpoint.url, token))
    schema = schemas["ask_user"]
    defs = schema.get("$defs") or {}
    for node in schema.get("properties", {}).values():
        if isinstance(node, dict) and "$ref" in node:
            assert str(node["$ref"]).removeprefix("#/$defs/") in defs
    if "$defs" in schema:
        assert isinstance(defs, dict) and defs

    problems = resolve_schema(schema, defs)
    questions = resolve_schema(problems["properties"]["questions"], defs)
    items = resolve_schema(questions["items"], defs)
    assert set(items["properties"]) >= {
        "question",
        "header",
        "options",
        "multiple",
    }
    required_question = set(items.get("required", []))
    assert {"question", "header", "options"} <= required_question
    assert "multiple" not in required_question

    options = resolve_schema(items["properties"]["options"], defs)
    option = resolve_schema(options["items"], defs)
    assert set(option["properties"]) >= {"label", "description"}
    required_option = set(option.get("required", []))
    assert "label" in required_option
    assert "description" not in required_option


def test_the_ask_user_description_has_the_schema_hint_and_limits(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1", "reasoning")

    async def description() -> tuple[str, str]:
        headers = {"Authorization": f"Bearer {token}"}
        client = httpx2.AsyncClient(headers=headers)
        async with (
            client,
            streamable_http_client(endpoint.url, http_client=client) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tool = next(
                tool for tool in (await session.list_tools()).tools if tool.name == "ask_user"
            )
            return str(tool.description or ""), str(tool.input_schema)

    text, schema = run(description())
    for field in ("question", "header", "options", "label", "description", "multiple"):
        assert field in schema
    assert (
        "1 to 4 questions; header: a tab name of at most 24 characters; 2 to 6 options "
        "with different labels of at most 80 characters; multiple: true when more than one "
        "can be chosen."
    ) in text


def test_the_memory_and_todo_tools_are_always_loaded() -> None:
    """The ten memory and todo tools carry alwaysLoad."""
    assert {
        "mem_read",
        "mem_write",
        "mem_append",
        "mem_str_replace",
        "mem_forget",
        "mem_note",
        "ask_user",
        "todo_list",
        "todo_add",
        "todo_move",
        "todo_prio",
    } <= set(ALWAYS_LOADED)


def test_the_key_channel_tools_are_never_deferred(endpoint: Endpoint) -> None:
    """Claude Code must keep these in its prompt, not behind tool search."""
    token = endpoint.issue("S-1", "reasoning")

    meta = run(tool_meta(endpoint.url, token))

    marked = {name for name, value in meta.items() if value == {"anthropic/alwaysLoad": True}}
    assert marked == {
        "list_sessions",
        "list_connections",
        "send_message",
        "ask_user",
        "set_title",
        "mem_read",
        "mem_write",
        "mem_append",
        "mem_str_replace",
        "mem_forget",
        "mem_note",
        "todo_list",
        "todo_add",
        "todo_move",
        "todo_prio",
    }

    _, answer = run(
        call(
            endpoint.url,
            token,
            "send_message",
            {"to": {"session": "S-nope"}, "text": "hello"},
        )
    )
    assert answer is not None and answer[0] is True
    assert "not open" in json.dumps(answer[1])


def test_the_checkpoint_tool_is_wired_for_a_worker(endpoint: Endpoint) -> None:
    token = endpoint.issue("W-1", "worker")
    _, answer = run(call(endpoint.url, token, "checkpoint", {"number": 1, "summary": "x"}))
    assert answer is not None and answer[0] is True
    assert "not open" in json.dumps(answer[1])


def test_memory_and_todo_calls_go_through_the_session(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1", "reasoning")
    _, listing = run(call(endpoint.url, token, "mem_list"))
    assert listing is not None and listing[0] is False
    assert "project.md" in listing[1]

    _, read = run(call(endpoint.url, token, "mem_read", {"path": "project.md"}))
    assert read is not None and read[0] is False
    assert "version" in read[1] and "a fact" in read[1]

    _, todo = run(call(endpoint.url, token, "todo_list"))
    assert todo is not None and todo[0] is False
    assert "doing" in todo[1]


def test_the_endpoint_remembers_that_a_session_listed_the_tools(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1", "worker")
    assert not endpoint.mcp.has_listed("S-1")
    run(call(endpoint.url, token))
    assert endpoint.mcp.has_listed("S-1")
    assert not endpoint.mcp.has_listed("S-2")
    endpoint.issue("S-1", "worker")  # a new token is a new start: not listed yet
    assert not endpoint.mcp.has_listed("S-1")


def test_the_wrong_token_is_refused(endpoint: Endpoint) -> None:
    token = endpoint.issue("S-1")
    assert refused(endpoint.url, None)
    assert refused(endpoint.url, TOKEN)  # the UI token is not an MCP token
    assert refused(endpoint.url, "nope")
    endpoint.mcp.forget("S-1")
    assert refused(endpoint.url, token)  # revoked


def test_another_projects_token_is_refused(endpoint: Endpoint, tmp_path: Path) -> None:
    other_root = tmp_path / "other"
    other_meta = other_root / "o-notes"
    (other_meta / "memory").mkdir(parents=True)
    (other_meta / "chassis.toml").write_text(
        'name = "other"\n\n[project]\nid = "test-mcp-0002"\n', encoding="utf-8", newline="\n"
    )
    port = _free_port()
    settings = Settings(
        root=other_root,
        port=port,
        meta_dir=other_meta,
        state_dir=tmp_path / "other-state",
        connections_file=tmp_path / "other-connections.toml",
        token="other-ui-token",
    )
    app = create_app(settings)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        foreign = endpoint.issue("S-1")
        assert refused(f"http://127.0.0.1:{port}/mcp/", foreign)
        own = app.state.mcp.register(
            memory_context(
                other_meta,
                tmp_path / "other-state" / "staging.sqlite",
                other_root,
                session_id="O-1",
            )
        )
        tools, _ = run(call(f"http://127.0.0.1:{port}/mcp/", own))
        assert "mem_list" in tools
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_wrong_host_is_refused(endpoint: Endpoint) -> None:
    response = httpx2.post(
        endpoint.url,
        headers={
            "Host": "evil.example",
            "Authorization": f"Bearer {endpoint.issue('S-1')}",
            "content-type": "application/json",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        timeout=10,
    )
    assert response.status_code == 403


def test_the_mcp_path_never_escapes_to_the_api(endpoint: Endpoint) -> None:
    response = httpx2.get(
        f"http://127.0.0.1:{endpoint.port}/mcp/../api/health",
        headers={"Authorization": f"Bearer {endpoint.issue('S-1')}"},
        timeout=10,
        follow_redirects=False,
    )
    assert response.status_code in (401, 403, 404)
    assert "meta_dir" not in response.text


def test_path_normalization_for_the_token_exemption() -> None:
    assert is_mcp_path("/mcp")
    assert is_mcp_path("/mcp/")
    assert is_mcp_path("/mcp/p/chassis/")
    assert not is_mcp_path("/mcp/../api/health")
    assert not is_mcp_path("/mcp/../../api/health")
    assert not is_mcp_path("/api/health")
    assert not is_mcp_path("/mcp-api/x")


def test_a_tool_call_is_logged_without_its_values(
    endpoint: Endpoint, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.core import logs

    token = endpoint.issue("S-1")
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    logs.configure("ai_supp")
    try:
        run(call(endpoint.url, token, "mem_read", {"path": "project.md"}))
    finally:
        logs.configure("info")
    lines = [record for record in caplog.records if getattr(record, "event", "") == "tool.call"]
    assert lines
    messages = " ".join(record.getMessage() for record in lines)
    assert "tool=mem_read" in messages
    assert 'args="path,scope"' in messages
    assert "a fact" not in messages  # the content is never logged
    sessions = [getattr(record, "session", "") for record in lines]
    assert "S-1" in sessions, sessions


def test_a_worker_has_no_mem_note_and_a_lead_forget_is_applied(endpoint: Endpoint) -> None:
    memory = endpoint.meta / "memory" / "profile.md"
    memory.write_text("- a fact [stated]\n", encoding="utf-8", newline="\n")
    before = memory.read_text(encoding="utf-8")

    worker = endpoint.issue("W-1", "worker")
    _, answer = run(
        call(
            endpoint.url,
            worker,
            "mem_note",
            {"text": "- a fact [stated]", "kind": "forget", "target": "profile.md"},
        )
    )
    assert answer is not None and answer[0] is True
    assert memory.read_text(encoding="utf-8") == before

    lead = endpoint.issue("S-1", "reasoning")
    _, answer = run(
        call(
            endpoint.url,
            lead,
            "mem_note",
            {"text": "- a fact [stated]", "kind": "forget", "target": "profile.md"},
        )
    )
    assert answer is not None and answer[0] is False
    assert json.loads(answer[1])["status"] == "applied"
    assert "- a fact [stated]" not in memory.read_text(encoding="utf-8")
