"""Fixtures for the run registry tests: synthetic run dirs with real shapes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import (
    AUTH,
    BASE_URL,
    LOST_RUN_ID,
    PORT,
    RUN_ID,
    TMUX_RUN_ID,
    TOKEN,
    dead_pid,
    event_lines,
    write_log,
    write_meta,
)

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry


@pytest.fixture()
def runs_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "state" / "runs"
    directory.mkdir(parents=True)
    write_log(directory, RUN_ID, event_lines())
    write_meta(
        directory,
        RUN_ID,
        status="done",
        ended_at="2026-10-20T10:05:00+00:00",
        extra_unknown_field="ignored",
    )
    write_log(directory, LOST_RUN_ID, [event_lines()[0]])
    write_meta(
        directory,
        LOST_RUN_ID,
        status="running",
        started_at="2026-10-20T09:00:00+00:00",
        pid=dead_pid(),
    )
    write_log(directory, TMUX_RUN_ID, [event_lines()[0]])
    write_meta(
        directory,
        TMUX_RUN_ID,
        status="running",
        started_at="2026-10-20T08:00:00+00:00",
        tmux="chassis-test-deepseek",
    )
    return directory


@pytest.fixture()
def registry(runs_dir: Path) -> RunRegistry:
    return RunRegistry(runs_dir)


@pytest.fixture()
def settings(runs_dir: Path) -> Settings:
    return Settings(
        root=runs_dir.parent.parent,
        port=PORT,
        token=TOKEN,
        state_dir=runs_dir.parent,
    )


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), headers=AUTH, base_url=BASE_URL)
