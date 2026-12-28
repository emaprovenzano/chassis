"""Real context window, earlier-history paging, reopen, tiers."""

# ruff: noqa: F811  (fixtures are imported from test_external)

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fake_engine import SDK_SESSION_ID, FakeEngine
from fastapi.testclient import TestClient
from session_helpers import wait_status
from test_external import (  # noqa: F401  (fixtures)
    DS,
    HOT,
    IDLE,
    ORCHESTRATOR,
    TOKEN,
    assistant,
    chunk_text,
    client,
    env,
    fake_engine,
    get,
    line,
    post,
    tool_result,
    user,
    write_run,
    write_transcript,
)

from chassis.external import live
from chassis.sessions import external_resume as external_resume_module


def result_line(window: int | None = 1_000_000, key: str = "model_usage") -> str:
    usage = {"claude-opus-5-5": {"contextWindow": window}} if window else {}
    return line(type="result", subtype="success", is_error=False, result="ok", **{key: usage})


def assistant_usage(tokens: int) -> str:
    return line(
        type="assistant",
        message={
            "role": "assistant",
            "content": [{"type": "text", "text": "x"}],
            "usage": {"input_tokens": 1000, "cache_read_input_tokens": tokens - 1000},
        },
    )


# -- context window --------------------------------------------------------


@pytest.mark.parametrize("key", ["model_usage", "modelUsage"])
def test_context_window_comes_from_result_model_usage(
    client: TestClient, env: dict[str, Path], key: str
) -> None:
    write_run(env, "20261020-w", "worker", connection="claude-pro", model="opus")
    (env["runs"] / "20261020-w.jsonl").write_text(
        "\n".join([assistant_usage(408_000), result_line(key=key)]) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    run = get(client, "/api/runs/20261020-w")
    assert run["context_tokens"] == 408_000
    assert run["context_window"] == 1_000_000
    assert run["context_tokens"] / run["context_window"] == pytest.approx(0.408)
    assert run["last_result_seq"] == 1


def test_context_window_falls_back_before_any_result(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_run(env, "20261020-w", "worker", connection="claude-pro", model="opus")
    (env["runs"] / "20261020-w.jsonl").write_text(
        assistant_usage(5000) + "\n", encoding="utf-8", newline="\n"
    )
    run = get(client, "/api/runs/20261020-w")
    assert run["context_window"] == 200_000
    assert run["last_result_seq"] is None


def test_later_result_replaces_window(client: TestClient, env: dict[str, Path]) -> None:
    write_run(env, "20261020-w", "worker", connection="claude-pro", model="opus")
    (env["runs"] / "20261020-w.jsonl").write_text(
        "\n".join([result_line(200_000), assistant_usage(10), result_line(1_000_000)]) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    run = get(client, "/api/runs/20261020-w")
    assert run["context_window"] == 1_000_000
    assert run["last_result_seq"] == 2


def test_a_turn_end_counts_as_the_last_result(client: TestClient, env: dict[str, Path]) -> None:
    write_run(env, "20261020-w", "session", connection="claude-pro", model="opus")
    update = line(
        source="acp",
        ts="2026-10-20T10:00:01Z",
        type="update",
        update={
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": "x"},
        },
    )
    turn_end = line(
        source="acp",
        ts="2026-10-20T10:00:02Z",
        type="turn_end",
        turn={"stopReason": "end_turn", "is_error": False, "text": None},
    )
    (env["runs"] / "20261020-w.jsonl").write_text(
        "\n".join([update, turn_end, update, turn_end]) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    run = get(client, "/api/runs/20261020-w")
    assert run["last_result_seq"] == 3


# -- history ---------------------------------------------------------------


def long_transcript(turns: int = 12) -> list[str]:
    lines: list[str] = []
    for i in range(turns):
        lines.append(user(f"q{i}"))
        call = {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": "ls"}}
        lines.append(assistant([call], message_id=f"m{i}a"))
        lines.append(tool_result(f"t{i}", f"out{i}"))
        lines.append(assistant([{"type": "text", "text": f"a{i}"}], message_id=f"m{i}b"))
    return lines


@pytest.fixture()
def resumed(client: TestClient, env: dict[str, Path]) -> str:
    path = write_transcript(env, IDLE, long_transcript())
    response = post(client, f"/api/runs/cc-{IDLE}/resume", {"kind": "worker"})
    assert response.status_code == 200, response.text
    with path.open("a", encoding="utf-8") as handle:  # written by the resumed engine
        handle.write(user("after the resume") + "\n")
    return response.json()["run_id"]


def test_history_pages_by_message_with_tool_pairs(client: TestClient, resumed: str) -> None:
    first = get(client, f"/api/sessions/{resumed}/history")
    assert first["total_messages"] == 36  # 12 x (user, assistant tool call + result, assistant)
    assert first["next_cursor"] == "16"
    seqs = [e["seq"] for e in first["events"]]
    assert seqs == sorted(seqs) and seqs[-1] == -1 and all(s < 0 for s in seqs)
    texts = [chunk_text(e) for e in first["events"] if chunk_text(e) is not None]
    assert "after the resume" not in texts and texts[-1] == "a11"
    # page boundary never splits a tool call from its result
    assert first["events"][0]["update"]["sessionUpdate"] == "tool_call"
    assert first["events"][1]["update"]["sessionUpdate"] == "tool_call_update"
    assert first["events"][1]["update"]["toolCallId"] == first["events"][0]["update"]["toolCallId"]

    second = get(client, f"/api/sessions/{resumed}/history?before=16")
    assert second["next_cursor"] is None
    assert chunk_text(second["events"][0]) == "q0"
    assert second["events"][-1]["seq"] < first["events"][0]["seq"]
    assert [e["update"]["sessionUpdate"] for e in second["events"] if e["type"] == "update"].count(
        "tool_call_update"
    ) == 5
    # stable: same cursor, same page
    assert get(client, f"/api/sessions/{resumed}/history?before=16") == second


def test_history_custom_page_size_and_cursor_bounds(client: TestClient, resumed: str) -> None:
    page = get(client, f"/api/sessions/{resumed}/history?messages=3&before=2")
    assert page["next_cursor"] is None
    assert [chunk_text(e) for e in page["events"] if chunk_text(e) is not None] == ["q0"]
    assert page["events"][-1]["update"]["sessionUpdate"] == "tool_call_update"
    bad_cursor = client.get(f"/api/sessions/{resumed}/history?before=x")
    assert bad_cursor.status_code == 400
    bad_size = client.get(f"/api/sessions/{resumed}/history?messages=0")
    assert bad_size.status_code == 422
    beyond = get(client, f"/api/sessions/{resumed}/history?before=999")
    assert beyond["next_cursor"] == "16"


def test_history_without_earlier_source_is_empty(client: TestClient) -> None:
    created = client.post("/api/sessions", json={"connection": "deepseek"}).json()
    page = get(client, f"/api/sessions/{created['run_id']}/history")
    assert page == {"events": [], "next_cursor": None, "total_messages": 0}
    assert client.get("/api/sessions/nope/history").status_code == 404


def test_history_source_stored_in_meta(client: TestClient, resumed: str) -> None:
    run = get(client, f"/api/runs/{resumed}")
    assert run["resumed_from"] == f"cc-{IDLE}"
    assert run["resumed_from_lines"] == 48


# -- reopen ----------------------------------------------------------------


def make_done_session(client: TestClient, **body: Any) -> str:
    created = client.post("/api/sessions", json={"connection": "deepseek", **body}).json()
    sid = created["run_id"]
    assert post(client, f"/api/sessions/{sid}/messages", {"text": "hello"}).status_code == 202
    wait_status(client, sid, "idle")
    assert client.post(f"/api/sessions/{sid}/close").status_code == 200
    assert get(client, f"/api/runs/{sid}")["effective_status"] == "done"
    return sid


def test_reopen_done_session_resumes_same_sdk_id(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    sid = make_done_session(client)
    response = post(client, f"/api/sessions/{sid}/reopen")
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["effective_status"] == "idle"
    assert run["live"] is True
    assert run["ended_at"] is None
    assert fake_engine.start_calls[-1].resume_session_id == SDK_SESSION_ID
    # usable again, same run files
    assert post(client, f"/api/sessions/{sid}/messages", {"text": "again"}).status_code == 202
    wait_status(client, sid, "idle")
    assert fake_engine.sessions[-1].sent == ["again"]
    # already attached: no second engine
    starts = len(fake_engine.start_calls)
    assert post(client, f"/api/sessions/{sid}/reopen").status_code == 200
    assert len(fake_engine.start_calls) == starts


def test_reopen_keeps_orchestrator_prompt_and_tools(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_transcript(env, IDLE, [user("x"), assistant([], model="claude-opus-4")])
    sid = post(client, f"/api/runs/cc-{IDLE}/resume", {"kind": "reasoning"}).json()["run_id"]
    assert client.post(f"/api/sessions/{sid}/close").status_code == 200
    assert post(client, f"/api/sessions/{sid}/reopen").status_code == 200
    config = fake_engine.start_calls[-1]
    assert config.resume_session_id == IDLE
    assert config.system_prompt_append == ORCHESTRATOR
    assert set(config.mcp_servers) == {"chassis"}
    assert get(client, f"/api/runs/{sid}")["resumed_from"] == f"cc-{IDLE}"


def test_reopen_live_external_is_409_unless_takeover(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = make_done_session(client)
    starts = len(fake_engine.start_calls)
    entry = live.LiveSession(SDK_SESSION_ID, 4242, "interactive", str(env["root"].resolve()))
    state = {"alive": True}

    def registry(_dir: Path) -> dict[str, live.LiveSession]:
        return {SDK_SESSION_ID: entry} if state["alive"] else {}

    signals: list[int] = []

    def terminate(pid: int) -> None:
        signals.append(pid)
        state["alive"] = False

    monkeypatch.setattr(live, "PROC_FS", True)  # a process the registry proves is the session's
    monkeypatch.setattr(live, "WINDOWS", False)
    monkeypatch.setattr(live, "read_registry", registry)
    monkeypatch.setattr(live, "terminate", terminate)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_POLL_S", 0.01)

    response = post(client, f"/api/sessions/{sid}/reopen")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "external_session_live",
        "pid": 4242,
        "kind": "interactive",
    }
    assert signals == [] and len(fake_engine.start_calls) == starts

    response = post(client, f"/api/sessions/{sid}/reopen", {"takeover": True})
    assert response.status_code == 200, response.text
    assert signals == [4242]
    assert len(fake_engine.start_calls) == starts + 1


def test_reopen_restorable_idle_session_and_errors(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_run(env, "S-old", "session", status="idle", engine_session_id=DS, live=False)
    response = post(client, "/api/sessions/S-old/reopen")
    assert response.status_code == 200, response.text
    assert fake_engine.start_calls[-1].resume_session_id == DS
    write_run(env, "S-nosdk", "session", status="done")
    assert post(client, "/api/sessions/S-nosdk/reopen").status_code == 400
    write_run(env, "20261020-w", "worker")
    assert post(client, "/api/sessions/20261020-w/reopen").status_code == 404
    assert post(client, "/api/sessions/missing/reopen").status_code == 404


def test_reopen_engine_failure_leaves_session_done(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    sid = make_done_session(client)
    fake_engine.start_error = RuntimeError("boom")
    assert post(client, f"/api/sessions/{sid}/reopen").status_code == 502
    assert get(client, f"/api/runs/{sid}")["effective_status"] == "done"


# -- tiers -----------------------------------------------------------------


def test_tiers(client: TestClient, env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    write_transcript(env, IDLE, [user("idle"), assistant([], model="claude-opus-4")])
    write_transcript(env, HOT, [user("sdk")], age_s=1)
    sdk_entry = live.LiveSession(HOT, 99, "sdk-cli", str(env["root"].resolve()))
    monkeypatch.setattr(live, "read_registry", lambda _d: {HOT: sdk_entry})
    assert get(client, f"/api/runs/cc-{IDLE}")["tier"] == "orchestrator"
    assert get(client, f"/api/runs/cc-{HOT}")["tier"] == "subshell"
    monkeypatch.setattr(live, "read_registry", lambda _d: {})

    write_run(env, "20261020-w", "worker")
    write_run(env, "S-docs", "session", role="docs")
    write_run(env, "S-child", "session", role="docs", parent="S-docs")
    write_run(env, "S-plain", "session")
    write_run(env, "S-reason", "session", role="reasoning")
    assert get(client, "/api/runs/20261020-w")["tier"] == "subshell"
    assert get(client, "/api/runs/S-docs")["tier"] == "subshell"
    assert get(client, "/api/runs/S-child")["tier"] == "subshell"
    assert get(client, "/api/runs/S-plain")["tier"] == "subshell"
    assert get(client, "/api/runs/S-reason")["tier"] == "orchestrator"

    # a docs session taken over from an external interactive one is an orchestrator
    resumed = post(client, f"/api/runs/cc-{IDLE}/resume", {"kind": "worker"}).json()
    assert resumed["tier"] == "orchestrator"
    fresh = client.post("/api/sessions", json={"connection": "deepseek"}).json()
    assert fresh["tier"] == "subshell"
    write_run(env, "S-child2", "session", role="docs", parent="S-x", resumed_from="cc-zzz")
    assert get(client, "/api/runs/S-child2")["tier"] == "subshell"


def test_last_result_seq_tracks_session_log(client: TestClient) -> None:
    sid = make_done_session(client)
    events = get(client, f"/api/runs/{sid}/events")
    last = max(e["seq"] for e in events if e["type"] == "turn_end")
    assert get(client, f"/api/runs/{sid}")["last_result_seq"] == last
