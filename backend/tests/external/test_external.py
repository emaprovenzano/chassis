"""External Claude Code sessions: listing, dedup, events, liveness and resume."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sessions"))

from fake_engine import FakeEngine  # noqa: E402
from session_helpers import AUTH, BASE_URL, PORT, TOKEN, WS_BASE_URL  # noqa: E402

from chassis import prompts
from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.external import live
from chassis.external.sessions import ExternalSessions
from chassis.external.transcript import encode_root
from chassis.sessions import external_resume as external_resume_module
from chassis.sessions.launch import _strip_frontmatter

ORCHESTRATOR = _strip_frontmatter(prompts.load("orchestrator"))

CONNECTIONS_TOML = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"
endpoint = "https://api.deepseek.com/anthropic"
"""


def chunk_text(event: dict) -> str | None:
    """Text of a message/thought chunk event, ``None`` for anything else."""
    update = event.get("update") or {}
    if update.get("sessionUpdate") not in {
        "user_message_chunk",
        "agent_message_chunk",
        "agent_thought_chunk",
    }:
        return None
    return (update.get("content") or {}).get("text")


IDLE = "11111111-1111-4111-8111-111111111111"
HOT = "22222222-2222-4222-8222-222222222222"
WORKER = "33333333-3333-4333-8333-333333333333"
OWNED = "44444444-4444-4444-8444-444444444444"
DS = "55555555-5555-4555-8555-555555555555"
SECRET = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"


def line(**fields: Any) -> str:
    return json.dumps(fields)


def user(text: str, ts: str = "2026-10-20T10:00:00.000Z", **extra: Any) -> str:
    return line(
        type="user",
        uuid="u",
        timestamp=ts,
        message={"role": "user", "content": text},
        isSidechain=False,
        **extra,
    )


def assistant(
    blocks: list[dict[str, Any]],
    model: str = "claude-opus-4",
    message_id: str | None = None,
    **extra: Any,
) -> str:
    message: dict[str, Any] = {"role": "assistant", "model": model, "content": blocks}
    if message_id is not None:
        message["id"] = message_id
    return line(
        type="assistant",
        uuid="a",
        timestamp="2026-10-20T10:00:05.000Z",
        message=message,
        **{"isSidechain": False, **extra},
    )


def tool_result(tool_use_id: str, text: str, **extra: Any) -> str:
    return line(
        type="user",
        timestamp="2026-10-20T10:00:06.000Z",
        message={
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": text}],
        },
        **{"isSidechain": False, **extra},
    )


@pytest.fixture()
def env(tmp_path: Path) -> dict[str, Path]:
    root = tmp_path / "project"
    (root / "demo-notes").mkdir(parents=True)
    (root / "demo-notes" / "chassis.toml").write_text(
        'name = "project"\n\n[project]\nid = "test-external-1"\n', encoding="utf-8", newline="\n"
    )
    claude = tmp_path / "claude"
    transcripts = claude / "projects" / encode_root(root.resolve())
    transcripts.mkdir(parents=True)
    (claude / "sessions").mkdir()
    connections = tmp_path / "connections.toml"
    connections.write_text(CONNECTIONS_TOML, encoding="utf-8", newline="\n")
    return {
        "root": root,
        "claude": claude,
        "transcripts": transcripts,
        "connections": connections,
        "runs": root / ".chassis" / "runs",
    }


def write_transcript(env: dict[str, Path], sid: str, lines: list[str], age_s: float = 3600) -> Path:
    path = env["transcripts"] / f"{sid}.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    stamp = time.time() - age_s
    os.utime(path, (stamp, stamp))
    return path


@pytest.fixture()
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture()
def client(env: dict[str, Path], fake_engine: FakeEngine) -> Iterator[TestClient]:
    settings = Settings(
        root=env["root"],
        port=PORT,
        meta_dir=env["root"] / "demo-notes",
        state_dir=env["root"] / ".chassis",
        connections_file=env["connections"],
        claude_dir=env["claude"],
        token=TOKEN,
    )
    catalog = ConnectionCatalog(settings.connections_file)
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


def get(client: TestClient, path: str) -> Any:
    response = client.get(f"{path}{'&' if '?' in path else '?'}token={TOKEN}")
    assert response.status_code == 200, response.text
    return response.json()


def post(client: TestClient, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(f"{path}", json=body or {})


def write_run(env: dict[str, Path], run_id: str, kind: str, **extra: Any) -> None:
    env["runs"].mkdir(parents=True, exist_ok=True)
    meta = {
        "run_id": run_id,
        "task": run_id,
        "kind": kind,
        "connection": "deepseek",
        "model": "deepseek-v4-flash",
        "cwd": str(env["root"]),
        "status": "done",
        "started_at": "2026-10-20T09:00:00+00:00",
        **extra,
    }
    (env["runs"] / f"{run_id}.meta.json").write_text(
        json.dumps(meta), encoding="utf-8", newline="\n"
    )


# -- listing and summary ---------------------------------------------------


def test_lists_external_with_title_model_and_status(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_transcript(
        env,
        IDLE,
        [
            line(type="permission-mode", mode="default"),
            user("first question that is long enough to be a title"),
            line(type="mystery-type", whatever=1),
            assistant([{"type": "text", "text": "answer"}], model="claude-opus-4"),
            line(type="ai-title", aiTitle="Old title"),
            line(type="ai-title", aiTitle="Latest title"),
        ],
    )
    write_transcript(env, HOT, [user("hot one"), assistant([], model="deepseek-v4-flash")], age_s=5)
    runs = {run["run_id"]: run for run in get(client, "/api/runs")}
    idle = runs[f"cc-{IDLE}"]
    assert idle["kind"] == "external"
    assert idle["title"] == "Latest title"
    assert idle["model"] == "claude-opus-4"
    assert idle["connection"] == "claude-pro"
    assert idle["effective_status"] == "idle"
    assert idle["started_at"].startswith("2026-10-20T10:00:00")
    hot = runs[f"cc-{HOT}"]
    assert hot["effective_status"] == "running"
    assert hot["connection"] == "deepseek"
    assert hot["title"] == "hot one"
    assert get(client, f"/api/runs/cc-{IDLE}")["title"] == "Latest title"


def test_unknown_model_gives_unknown_connection(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(env, IDLE, [user("x"), assistant([], model="gpt-9")])
    assert get(client, f"/api/runs/cc-{IDLE}")["connection"] == "unknown"


def test_missing_external_is_404(client: TestClient) -> None:
    assert client.get("/api/runs/cc-nope").status_code == 404


# -- dedup -----------------------------------------------------------------


def test_dedup_excludes_chassis_sessions_and_workers(
    client: TestClient, env: dict[str, Path]
) -> None:
    for sid in (IDLE, WORKER, OWNED):
        write_transcript(env, sid, [user(f"t {sid}")])
    write_run(env, "S-1", "session", engine_session_id=OWNED)
    write_run(env, "20261020-w", "worker")
    (env["runs"] / "20261020-w.jsonl").write_text(
        line(type="system", subtype="init", session_id=WORKER) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    ids = {run["run_id"] for run in get(client, "/api/runs")}
    assert f"cc-{IDLE}" in ids
    assert f"cc-{WORKER}" not in ids
    assert f"cc-{OWNED}" not in ids
    assert client.get(f"/api/runs/cc-{WORKER}").status_code == 404
    assert get(client, f"/api/runs/cc-{OWNED}")["resumed_as"] == "S-1"


def test_parent_links_normalised(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(env, IDLE, [user("parent")])
    write_run(env, "w-bare", "worker", parent=IDLE)
    write_run(env, "w-cc", "worker", parent=f"cc-{IDLE}")
    write_run(env, "S-9", "session", engine_session_id=OWNED)
    write_run(env, "w-moved", "worker", parent=f"cc-{OWNED}")
    runs = {run["run_id"]: run for run in get(client, "/api/runs")}
    assert runs["w-bare"]["parent"] == f"cc-{IDLE}"
    assert runs["w-cc"]["parent"] == f"cc-{IDLE}"
    assert runs["w-moved"]["parent"] == "S-9"


# -- events ----------------------------------------------------------------


def test_events_pair_tool_use_and_result_and_ignore_unknown(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_transcript(
        env,
        IDLE,
        [
            line(type="file-history-snapshot", snapshot={}),
            user("hello"),
            assistant(
                [
                    {"type": "text", "text": "let me look"},
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}},
                ]
            ),
            tool_result("t1", "file.txt"),
            line(type="queue-operation", operation="enqueue"),
            user("meta", isMeta=True),
        ],
    )
    events = get(client, f"/api/runs/cc-{IDLE}/events")
    assert [e["update"]["sessionUpdate"] for e in events if e["type"] == "update"] == [
        "user_message_chunk",
        "agent_message_chunk",
        "tool_call",
        "tool_call_update",
    ]
    assert events[2]["update"]["toolCallId"] == events[3]["update"]["toolCallId"] == "t1"
    assert events[0]["seq"] == 1  # seq is the transcript line index
    page = get(client, f"/api/runs/cc-{IDLE}/events?after=1&limit=1")
    assert [e["seq"] for e in page] == [2]


def test_events_are_redacted(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(
        env,
        IDLE,
        [
            user(f"my key is {SECRET}"),
            assistant(
                [{"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": SECRET}}]
            ),
        ],
    )
    body = json.dumps(get(client, f"/api/runs/cc-{IDLE}/events"))
    assert SECRET not in body
    assert SECRET not in json.dumps(get(client, f"/api/runs/cc-{IDLE}"))


def test_sidechain_nests_under_single_open_task(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(
        env,
        IDLE,
        [
            user("go"),
            assistant(
                [{"type": "tool_use", "id": "task1", "name": "Task", "input": {"description": "d"}}]
            ),
            assistant([{"type": "text", "text": "inside"}], isSidechain=True),
            tool_result("task1", "done"),
            assistant([{"type": "text", "text": "orphan"}], isSidechain=True),
        ],
    )
    events = get(client, f"/api/runs/cc-{IDLE}/events")
    inside = next(e for e in events if chunk_text(e) == "inside")
    assert inside["parent_tool_call_id"] == "task1"
    assert all(chunk_text(e) != "orphan" for e in events)  # unresolvable: skipped
    summary = get(client, f"/api/runs/cc-{IDLE}")
    assert [s["tool_use_id"] for s in summary["subagents"]] == ["task1"]


def test_follow_websocket_tails_transcript(client: TestClient, env: dict[str, Path]) -> None:
    path = write_transcript(env, IDLE, [user("hello")])
    with client.websocket_connect(f"{WS_BASE_URL}/ws/runs/cc-{IDLE}") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["summary"]["kind"] == "external"
        assert [chunk_text(e) for e in snapshot["events"]] == ["hello"]
        with path.open("a", encoding="utf-8") as handle:
            handle.write(assistant([{"type": "text", "text": "more"}]) + "\n")
        message = ws.receive_json()
        while message["type"] != "events":
            message = ws.receive_json()
        assert [chunk_text(e) for e in message["events"]] == ["more"]


def test_externals_are_read_only(client: TestClient, env: dict[str, Path]) -> None:
    path = write_transcript(env, IDLE, [user("hello")])
    before = path.read_bytes()
    assert post(client, f"/api/runs/cc-{IDLE}/stop").status_code == 409
    assert path.read_bytes() == before


def test_mark_done_hides_idle_external(client: TestClient, env: dict[str, Path]) -> None:
    path = write_transcript(env, IDLE, [user("hello")])
    before = path.read_bytes()
    assert post(client, f"/api/runs/cc-{IDLE}/mark-done").status_code == 200
    assert f"cc-{IDLE}" not in {run["run_id"] for run in get(client, "/api/runs")}
    assert get(client, f"/api/runs/cc-{IDLE}")["run_id"] == f"cc-{IDLE}"
    hidden = env["root"] / ".chassis" / "external-hidden.json"
    data = json.loads(hidden.read_text(encoding="utf-8"))
    assert set(data) == {IDLE}
    assert "T" in data[IDLE]
    assert path.read_bytes() == before
    # unhide by editing the file
    hidden.write_text("[]", encoding="utf-8", newline="\n")
    assert f"cc-{IDLE}" in {run["run_id"] for run in get(client, "/api/runs")}


def test_mark_done_live_external_is_409(
    client: TestClient, env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", str(env["root"].resolve()))
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry})
    assert post(client, f"/api/runs/cc-{DS}/mark-done").status_code == 409
    assert f"cc-{DS}" in {run["run_id"] for run in get(client, "/api/runs")}
    assert not (env["root"] / ".chassis" / "external-hidden.json").exists()


# -- live detection --------------------------------------------------------


def write_registry(env: dict[str, Path], pid: int, sid: str, **fields: Any) -> None:
    entry = {"pid": pid, "sessionId": sid, "cwd": str(env["root"]), "kind": "interactive"}
    entry.update(fields)
    (env["claude"] / "sessions" / f"{pid}.json").write_text(
        json.dumps(entry), encoding="utf-8", newline="\n"
    )


def test_registry_live_session_exposes_pid_and_kind(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_transcript(env, IDLE, [user("x")])
    pid = os.getpid()
    start = live.read_proc_start(pid)
    write_registry(env, pid, IDLE, procStart=str(start))
    (env["claude"] / "sessions" / "7.key").write_text("peer-token", encoding="utf-8", newline="\n")
    run = get(client, f"/api/runs/cc-{IDLE}")
    assert run["external_pid"] == pid
    assert run["external_kind"] == "interactive"


ANSWER = [{"type": "text", "text": "done"}]


def test_registry_status_drives_running_and_awaiting_reply(
    client: TestClient, env: dict[str, Path]
) -> None:
    # A transcript touched a second ago still reads as idle when the registry says the turn ended.
    write_transcript(env, HOT, [user("hi"), assistant(ANSWER)], age_s=1)
    pid = os.getpid()
    write_registry(env, pid, HOT, procStart=str(live.read_proc_start(pid)), status="idle")
    run = get(client, f"/api/runs/cc-{HOT}")
    assert run["effective_status"] == "idle"
    assert run["awaiting_reply"] is True

    write_registry(env, pid, HOT, procStart=str(live.read_proc_start(pid)), status="busy")
    run = get(client, f"/api/runs/cc-{HOT}")
    assert run["effective_status"] == "running"
    assert run["awaiting_reply"] is False


def test_idle_session_never_answered_is_not_awaiting(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_transcript(env, IDLE, [user("hi")])
    pid = os.getpid()
    write_registry(env, pid, IDLE, procStart=str(live.read_proc_start(pid)), status="idle")
    assert get(client, f"/api/runs/cc-{IDLE}")["awaiting_reply"] is False


def test_stopped_process_does_not_hold_the_session(
    client: TestClient, env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Ctrl+Z'd or orphaned `claude` stays alive but cannot answer: the session is closed.
    write_transcript(env, IDLE, [user("hi"), assistant(ANSWER)])
    pid = os.getpid()
    write_registry(env, pid, IDLE, procStart=str(live.read_proc_start(pid)), status="idle")
    monkeypatch.setattr(live, "process_state", lambda _pid: "T")
    run = get(client, f"/api/runs/cc-{IDLE}")
    assert run["awaiting_reply"] is False
    assert run["external_pid"] is None


def test_without_a_live_process_nothing_awaits(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(env, IDLE, [user("hi"), assistant(ANSWER)])
    assert get(client, f"/api/runs/cc-{IDLE}")["awaiting_reply"] is False


@pytest.mark.skipif(not live.PROC_FS, reason="the start-time identity check needs /proc")
def test_registry_rejects_reused_pid(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(env, IDLE, [user("x")])
    write_registry(env, os.getpid(), IDLE, procStart="1")
    assert get(client, f"/api/runs/cc-{IDLE}")["external_pid"] is None


def test_unparsable_registry_falls_back_to_mtime(client: TestClient, env: dict[str, Path]) -> None:
    write_transcript(env, HOT, [user("x")], age_s=2)
    (env["claude"] / "sessions" / "12.json").write_text("{not json", encoding="utf-8", newline="\n")
    assert live.read_registry(env["claude"] / "sessions") is None
    assert get(client, f"/api/runs/cc-{HOT}")["effective_status"] == "running"
    resp = post(client, f"/api/runs/cc-{HOT}/resume")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "external_session_live"


# -- resume ----------------------------------------------------------------


def test_resume_idle_external_creates_session_with_same_resume_id(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_transcript(env, DS, [user("deepseek chat"), assistant([], model="deepseek-v4-flash")])
    response = post(client, f"/api/runs/cc-{DS}/resume", {"kind": "worker"})
    assert response.status_code == 200, response.text
    session = response.json()
    assert session["kind"] == "session"
    assert session["session_kind"] == "worker"
    assert session["connection"] == "deepseek"
    assert session["engine_session_id"] == DS
    assert session["parent"] is None
    config = fake_engine.start_calls[-1]
    assert config.resume_session_id == DS
    assert config.fork_session is False
    # one node: the external is hidden from the list and points at the session
    ids = {run["run_id"] for run in get(client, "/api/runs")}
    assert f"cc-{DS}" not in ids
    assert get(client, f"/api/runs/cc-{DS}")["resumed_as"] == session["run_id"]
    assert post(client, f"/api/runs/cc-{DS}/resume").status_code == 400


def test_resume_defaults_to_a_reasoning_session(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_transcript(env, IDLE, [user("claude chat"), assistant([], model="claude-opus-4")])
    response = post(client, f"/api/runs/cc-{IDLE}/resume")
    assert response.status_code == 200, response.text
    assert response.json()["session_kind"] == "reasoning"
    assert fake_engine.start_calls[-1].resume_session_id == IDLE


def test_resume_reasoning_gets_orchestrator_prompt_and_tools(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_transcript(env, IDLE, [user("claude chat"), assistant([], model="claude-opus-4")])
    response = post(client, f"/api/runs/cc-{IDLE}/resume", {"kind": "reasoning"})
    assert response.status_code == 200, response.text
    config = fake_engine.start_calls[-1]
    assert config.system_prompt_append == ORCHESTRATOR
    assert set(config.mcp_servers) == {"chassis"}


def test_resume_as_worker_has_memory_and_channel_tools(
    client: TestClient, env: dict[str, Path], fake_engine: FakeEngine
) -> None:
    write_transcript(env, DS, [user("x"), assistant([], model="deepseek-v4-flash")])
    assert post(client, f"/api/runs/cc-{DS}/resume", {"kind": "worker"}).status_code == 200
    config = fake_engine.start_calls[-1]
    assert config.system_prompt_append is None
    # The worker's ``chassis`` server carries the channel and checkpoint tools only.
    assert set(config.mcp_servers) == {"chassis"}


def test_resume_live_without_takeover_is_409(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", str(env["root"].resolve()))
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry})
    signals: list[int] = []
    monkeypatch.setattr(live, "terminate", signals.append)
    response = post(client, f"/api/runs/cc-{DS}/resume")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "external_session_live",
        "pid": 4242,
        "kind": "interactive",
    }
    assert signals == []
    assert fake_engine.start_calls == []


def test_takeover_terminates_then_resumes_after_exit(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "PROC_FS", True)  # a process the registry proves is the session's
    monkeypatch.setattr(live, "WINDOWS", False)
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", str(env["root"].resolve()))
    state = {"alive": True}
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry} if state["alive"] else {})
    order: list[str] = []

    def terminate(pid: int) -> None:
        assert pid == 4242
        order.append("sigterm")
        state["alive"] = False

    monkeypatch.setattr(live, "terminate", terminate)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_POLL_S", 0.01)
    response = post(client, f"/api/runs/cc-{DS}/resume", {"takeover": True})
    assert response.status_code == 200, response.text
    assert order == ["sigterm"]
    assert fake_engine.start_calls[-1].resume_session_id == DS


def test_takeover_still_running_is_409_and_never_resumes(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "PROC_FS", True)  # a process the registry proves is the session's
    monkeypatch.setattr(live, "WINDOWS", False)
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", str(env["root"].resolve()))
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry})
    signals: list[int] = []
    monkeypatch.setattr(live, "terminate", signals.append)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_TIMEOUT_S", 0.1)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_POLL_S", 0.01)
    response = post(client, f"/api/runs/cc-{DS}/resume", {"takeover": True})
    assert response.status_code == 409
    assert response.json()["detail"] == "external_session_still_running"
    assert signals == [4242]
    assert fake_engine.start_calls == []


def test_takeover_never_signals_process_outside_project_root(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", "/somewhere/else")
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry})
    signals: list[int] = []
    monkeypatch.setattr(live, "terminate", signals.append)
    response = post(client, f"/api/runs/cc-{DS}/resume", {"takeover": True})
    assert response.status_code == 409
    assert signals == []
    assert fake_engine.start_calls == []


def test_takeover_without_proc_needs_a_process_that_names_claude(
    client: TestClient,
    env: dict[str, Path],
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_transcript(env, DS, [user("x")])
    entry = live.LiveSession(DS, 4242, "interactive", str(env["root"].resolve()))
    monkeypatch.setattr(live, "read_registry", lambda _dir: {DS: entry})
    signals: list[int] = []
    monkeypatch.setattr(live, "terminate", signals.append)
    monkeypatch.setattr(live, "PROC_FS", False)
    monkeypatch.setattr(live, "WINDOWS", False)
    monkeypatch.setattr(live, "pid_alive", lambda pid: True)
    monkeypatch.setattr(live, "_names_claude", lambda pid: False)

    response = post(client, f"/api/runs/cc-{DS}/resume", {"takeover": True})

    assert response.status_code == 400
    assert "cannot be confirmed to be Claude Code" in response.json()["detail"]
    assert signals == [] and fake_engine.start_calls == []

    monkeypatch.setattr(live, "_names_claude", lambda pid: True)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_TIMEOUT_S", 0.1)
    monkeypatch.setattr(external_resume_module, "TAKEOVER_POLL_S", 0.01)
    post(client, f"/api/runs/cc-{DS}/resume", {"takeover": True})
    assert signals == [4242]


def test_takeover_is_refused_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "PROC_FS", False)
    monkeypatch.setattr(live, "WINDOWS", True)
    assert "Windows" in (live.takeover_refusal(4242) or "")


def test_resume_unknown_external_is_404(client: TestClient) -> None:
    assert post(client, "/api/runs/cc-missing/resume").status_code == 404
    assert post(client, "/api/runs/not-external/resume").status_code == 404


def test_hide_stores_the_time_and_an_old_list_is_still_read(
    env: dict[str, Path], tmp_path: Path
) -> None:
    hidden = tmp_path / "external-hidden.json"
    forgotten = tmp_path / "external-forgotten.json"
    external = ExternalSessions(
        env["root"],
        env["claude"],
        env["runs"],
        hidden_file=hidden,
        forgotten_file=forgotten,
    )
    write_transcript(env, IDLE, [user("hello")])

    external.hide(f"cc-{IDLE}")
    data = json.loads(hidden.read_text(encoding="utf-8"))
    assert set(data) == {IDLE}
    assert isinstance(data[IDLE], str) and "T" in data[IDLE]
    assert external.summary(f"cc-{IDLE}").title
    assert external.list() == []

    hidden.write_text(json.dumps([IDLE]), encoding="utf-8", newline="\n")
    assert external.hidden_items() == [(IDLE, None)]
    assert external.list() == []

    external.unhide(f"cc-{IDLE}")
    assert json.loads(hidden.read_text(encoding="utf-8")) == {}
    assert [item.run_id for item in external.list()] == [f"cc-{IDLE}"]
    with pytest.raises(FileNotFoundError):
        external.unhide(f"cc-{IDLE}")


def test_forget_moves_hidden_sessions_to_the_forgotten_list(
    env: dict[str, Path], tmp_path: Path
) -> None:
    hidden = tmp_path / "external-hidden.json"
    forgotten = tmp_path / "external-forgotten.json"
    external = ExternalSessions(
        env["root"],
        env["claude"],
        env["runs"],
        hidden_file=hidden,
        forgotten_file=forgotten,
    )
    path = write_transcript(env, IDLE, [user("hello")])
    external.hide(f"cc-{IDLE}")

    external.forget([IDLE, "not/a/session"])

    assert json.loads(forgotten.read_text(encoding="utf-8")) == [IDLE]
    assert json.loads(hidden.read_text(encoding="utf-8")) == {}
    assert external.list() == []
    assert external.hidden_items() == []
    with pytest.raises(FileNotFoundError):
        external.summary(f"cc-{IDLE}")
    assert path.exists()


def test_deleting_an_outside_session_puts_it_in_the_trash_and_restores_it(
    client: TestClient, env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    write_transcript(env, IDLE, [user("outside title")], age_s=600)

    deleted = client.delete(f"/api/sessions/cc-{IDLE}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "hidden"
    assert f"cc-{IDLE}" not in {run["run_id"] for run in get(client, "/api/runs")}

    trash = get(client, "/api/trash")
    item = next(entry for entry in trash if entry["run_id"] == f"cc-{IDLE}")
    assert item["kind"] == "external"
    assert item["title"] == "outside title"
    assert item["deleted_at"]

    manager = client.app.state.session_manager  # type: ignore[attr-defined]
    restored_one: list[Any] = []
    monkeypatch.setattr(
        manager._restorer, "restore_one", lambda summary: restored_one.append(summary)
    )
    response = client.post(f"/api/trash/cc-{IDLE}/restore")
    assert response.status_code == 200, response.text
    assert restored_one == []
    assert f"cc-{IDLE}" in {run["run_id"] for run in get(client, "/api/runs")}
    assert all(entry["run_id"] != f"cc-{IDLE}" for entry in get(client, "/api/trash"))


def test_purging_an_outside_session_forgets_it_and_keeps_its_transcript(
    client: TestClient, env: dict[str, Path]
) -> None:
    path = write_transcript(env, IDLE, [user("keep my file")], age_s=600)
    assert client.delete(f"/api/sessions/cc-{IDLE}").status_code == 200

    purged = client.post("/api/trash/purge", json={"run_ids": [f"cc-{IDLE}"]})

    assert purged.status_code == 200 and purged.json() == {"deleted": 1}
    assert all(entry["run_id"] != f"cc-{IDLE}" for entry in get(client, "/api/trash"))
    assert f"cc-{IDLE}" not in {run["run_id"] for run in get(client, "/api/runs")}
    assert path.exists()
    assert client.post(f"/api/trash/cc-{IDLE}/restore").status_code == 404


def test_an_old_hidden_list_lists_the_outside_session_with_the_file_time(
    client: TestClient, env: dict[str, Path]
) -> None:
    write_transcript(env, IDLE, [user("old hidden")], age_s=600)
    hidden = env["root"] / ".chassis" / "external-hidden.json"
    hidden.parent.mkdir(parents=True, exist_ok=True)
    hidden.write_text(json.dumps([IDLE]), encoding="utf-8", newline="\n")

    trash = get(client, "/api/trash")

    item = next(entry for entry in trash if entry["run_id"] == f"cc-{IDLE}")
    assert item["kind"] == "external"
    assert item["title"] == "old hidden"
    assert item["deleted_at"] == datetime.fromtimestamp(hidden.stat().st_mtime, UTC).isoformat()


def test_a_forgotten_session_has_no_path_even_when_its_transcript_exists(
    env: dict[str, Path], tmp_path: Path
) -> None:
    hidden = tmp_path / "external-hidden.json"
    forgotten = tmp_path / "external-forgotten.json"
    external = ExternalSessions(
        env["root"],
        env["claude"],
        env["runs"],
        hidden_file=hidden,
        forgotten_file=forgotten,
    )
    path = write_transcript(env, IDLE, [user("hello")])
    external.forget([IDLE])

    assert path.exists()
    with pytest.raises(FileNotFoundError):
        external.events(f"cc-{IDLE}")
    with pytest.raises(FileNotFoundError):
        external.line_count(f"cc-{IDLE}")
