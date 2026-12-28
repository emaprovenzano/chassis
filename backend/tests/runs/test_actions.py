"""Run actions: stop and mark-done for workers and sessions."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import (
    LOST_RUN_ID,
    RUN_ID,
    event_lines,
    write_log,
    write_meta,
)

RUNNING_TMUX_ID = "20261020-070000-S-00004"
ERROR_ID = "20261020-060000-S-00005"
IDLE_ID = "20261020-050000-S-00006"


def read_meta(runs_dir: Path, run_id: str) -> dict:
    return json.loads((runs_dir / f"{run_id}.meta.json").read_text(encoding="utf-8"))


def test_stop_legacy_worker_marks_it_done(client: TestClient, runs_dir: Path) -> None:
    write_meta(runs_dir, RUNNING_TMUX_ID, status="running")
    write_log(runs_dir, RUNNING_TMUX_ID, event_lines()[:1])

    response = client.post(f"/api/runs/{RUNNING_TMUX_ID}/stop")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "done"
    assert body["effective_status"] == "done"
    assert body["stopped"] is True
    assert body["ended_at"]
    persisted = read_meta(runs_dir, RUNNING_TMUX_ID)
    assert persisted["stopped"] is True
    assert persisted["ended_at"]
    assert (runs_dir / f"{RUNNING_TMUX_ID}.jsonl").exists()
    assert client.post(f"/api/runs/{RUNNING_TMUX_ID}/stop").status_code == 409


def test_stop_finished_run_conflicts(client: TestClient) -> None:
    response = client.post(f"/api/runs/{RUN_ID}/stop")

    assert response.status_code == 409


def test_stop_lost_run_marks_it_done(client: TestClient) -> None:
    response = client.post(f"/api/runs/{LOST_RUN_ID}/stop")

    assert response.status_code == 200
    assert response.json()["effective_status"] == "done"


def test_stop_unknown_run_is_404(client: TestClient) -> None:
    assert client.post("/api/runs/nope/stop").status_code == 404
    assert client.post("/api/runs/nope/mark-done").status_code == 404


def test_mark_done_error_run_sets_ended_at(client: TestClient, runs_dir: Path) -> None:
    write_meta(runs_dir, ERROR_ID, status="error", ended_at=None)

    response = client.post(f"/api/runs/{ERROR_ID}/mark-done")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert body["ended_at"]
    assert read_meta(runs_dir, ERROR_ID)["ended_at"]


def test_mark_done_keeps_existing_ended_at(client: TestClient, runs_dir: Path) -> None:
    write_meta(
        runs_dir,
        ERROR_ID,
        status="error",
        ended_at="2026-10-20T10:05:00+00:00",
    )

    response = client.post(f"/api/runs/{ERROR_ID}/mark-done")

    assert response.status_code == 200
    assert response.json()["ended_at"].startswith("2026-10-20T10:05:00")


def test_mark_done_lost_and_idle_workers(client: TestClient, runs_dir: Path) -> None:
    write_meta(runs_dir, IDLE_ID, status="idle")

    lost = client.post(f"/api/runs/{LOST_RUN_ID}/mark-done")
    idle = client.post(f"/api/runs/{IDLE_ID}/mark-done")

    assert lost.status_code == 200
    assert lost.json()["effective_status"] == "done"
    assert idle.status_code == 200
    assert idle.json()["effective_status"] == "done"
    assert (runs_dir / f"{LOST_RUN_ID}.jsonl").exists()
    assert (runs_dir / f"{IDLE_ID}.meta.json").exists()


def test_mark_done_finished_run_conflicts(client: TestClient) -> None:
    response = client.post(f"/api/runs/{RUN_ID}/mark-done")

    assert response.status_code == 409
