"""REST and WebSocket behaviour of the runs API."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import (
    LOST_RUN_ID,
    RUN_ID,
    TMUX_RUN_ID,
    WS_BASE_URL,
    assistant_line,
    event_lines,
    write_log,
    write_meta,
)
from starlette.websockets import WebSocketDisconnect

from chassis.runs import service as runs_api
from chassis.runs.registry import RunRegistry


def test_list_runs(client: TestClient) -> None:
    response = client.get("/api/runs")

    assert response.status_code == 200
    runs = response.json()
    assert [run["run_id"] for run in runs] == [RUN_ID, LOST_RUN_ID, TMUX_RUN_ID]


def test_list_runs_reports_status_and_cost(client: TestClient) -> None:
    runs = {run["run_id"]: run for run in client.get("/api/runs").json()}

    assert runs[RUN_ID]["effective_status"] == "done"
    assert runs[RUN_ID]["cost_usd"] == pytest.approx(0.1234)
    assert runs[RUN_ID]["num_turns"] == 4
    assert runs[RUN_ID]["now"] == "Bash: uv run pytest -q"
    assert runs[LOST_RUN_ID]["effective_status"] == "lost"


def test_get_run(client: TestClient) -> None:
    response = client.get(f"/api/runs/{RUN_ID}")

    assert response.status_code == 200
    assert response.json()["run_id"] == RUN_ID


def test_get_run_not_found(client: TestClient) -> None:
    assert client.get("/api/runs/does-not-exist").status_code == 404


def test_events_pagination(client: TestClient) -> None:
    response = client.get(f"/api/runs/{RUN_ID}/events?after=4&limit=2")

    assert response.status_code == 200
    assert [event["seq"] for event in response.json()] == [5, 6]


def test_events_not_found(client: TestClient) -> None:
    response = client.get("/api/runs/does-not-exist/events")

    assert response.status_code == 404


def test_events_redact_secrets(client: TestClient) -> None:
    events = client.get(f"/api/runs/{RUN_ID}/events").json()

    secret = next(
        event
        for event in events
        if event["update"]
        and event["update"].get("toolCallId") == "toolu_03"
        and event["update"]["sessionUpdate"] == "tool_call_update"
    )
    text = secret["update"]["content"][0]["content"]["text"]
    assert "sk-abcdefghijklmnopqrstuvwx" not in text
    assert "API_KEY=***" in text
    assert "TOKEN=***" in text


def test_websocket_follower_offloads_registry_reads(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC5: registry reads must run in worker threads, not on the event loop."""
    calls: list[str] = []
    real_to_thread = asyncio.to_thread

    async def recording_to_thread(fn, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(getattr(fn, "__name__", repr(fn)))
        return await real_to_thread(fn, *args, **kwargs)

    monkeypatch.setattr(runs_api.asyncio, "to_thread", recording_to_thread)

    with client.websocket_connect(f"{WS_BASE_URL}/ws/runs/{TMUX_RUN_ID}") as websocket:
        websocket.receive_json()  # snapshot

    assert "summary" in calls
    assert "snapshot" in calls


def test_websocket_snapshot_then_appended_events(client: TestClient, runs_dir: Path) -> None:
    with client.websocket_connect(f"{WS_BASE_URL}/ws/runs/{TMUX_RUN_ID}") as websocket:
        snapshot = websocket.receive_json()

        assert snapshot["type"] == "snapshot"
        assert snapshot["summary"]["run_id"] == TMUX_RUN_ID
        assert snapshot["events"]

        appended = assistant_line({"type": "text", "text": "appended line"})
        with (runs_dir / f"{TMUX_RUN_ID}.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(appended) + "\n")

        message = websocket.receive_json()

        assert message["type"] == "events"
        texts = [
            event["update"]["content"]["text"]
            for event in message["events"]
            if event["update"] and event["update"]["sessionUpdate"] == "agent_message_chunk"
        ]
        assert texts == ["appended line"]


def test_websocket_sends_summary_when_status_changes(client: TestClient, runs_dir: Path) -> None:
    with client.websocket_connect(f"{WS_BASE_URL}/ws/runs/{TMUX_RUN_ID}") as websocket:
        websocket.receive_json()  # snapshot

        write_meta(
            runs_dir,
            TMUX_RUN_ID,
            status="done",
            ended_at="2026-10-20T08:10:00+00:00",
        )

        for _ in range(5):
            message = websocket.receive_json()
            if message["type"] == "summary":
                break

        assert message["type"] == "summary"
        assert message["summary"]["effective_status"] == "done"


def test_websocket_unknown_run_is_closed(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"{WS_BASE_URL}/ws/runs/does-not-exist") as websocket,
    ):
        websocket.receive_json()


def test_websocket_requires_token(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        client.websocket_connect(
            f"{WS_BASE_URL}/ws/runs/{RUN_ID}", headers={"x-chassis-token": "wrong"}
        ) as websocket,
    ):
        websocket.receive_json()

    assert exc_info.value.code == 1008


def test_events_redact_tool_input(client: TestClient, runs_dir: Path) -> None:
    line = assistant_line(
        {
            "type": "tool_use",
            "id": "toolu_secret",
            "name": "Bash",
            "input": {"command": "TOKEN=abc123"},
        }
    )
    with (runs_dir / f"{RUN_ID}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")

    events = client.get(f"/api/runs/{RUN_ID}/events").json()

    tool_use = next(
        event
        for event in events
        if event["update"] and event["update"].get("toolCallId") == "toolu_secret"
    )
    assert tool_use["update"]["rawInput"]["command"] == "TOKEN=***"


def test_snapshot_ignores_partial_line(runs_dir: Path) -> None:
    path = runs_dir / f"{TMUX_RUN_ID}.jsonl"
    partial = '{"type": "assistant", "message": '
    with path.open("a", encoding="utf-8") as handle:
        handle.write(partial)  # a write cut mid-line

    events, seq, offset = RunRegistry(runs_dir).snapshot(TMUX_RUN_ID)

    assert seq == 1  # only the init line is complete
    assert events
    assert offset == path.stat().st_size - len(partial)


@pytest.mark.parametrize(
    "extra",
    [
        {"kind": "worker", "tmux": "chassis-old", "role": "code"},
        {"kind": "memflush", "tmux": "chassis-mf-1", "note_ids": [1, 2], "flush_applied": True},
        {"kind": "session", "session_kind": "draft", "hidden": True},
    ],
)
def test_runs_written_before_t037_still_list_and_open(
    client: TestClient, runs_dir: Path, extra: dict
) -> None:
    """Dispatcher, memflush and spec-draft runs on disk stay readable."""
    run_id = "20261010-090000-S-00900"
    write_meta(runs_dir, run_id, status="done", ended_at="2026-10-10T09:05:00+00:00", **extra)
    write_log(runs_dir, run_id, event_lines())

    listed = client.get("/api/runs")
    assert listed.status_code == 200
    assert run_id in {run["run_id"] for run in listed.json()}
    assert client.get(f"/api/runs/{run_id}").status_code == 200
    events = client.get(f"/api/runs/{run_id}/events")
    assert events.status_code == 200 and events.json()
