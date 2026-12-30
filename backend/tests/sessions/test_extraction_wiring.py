"""What asks for an extraction, and the headless session it runs in."""

from __future__ import annotations

import json
from pathlib import Path

from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session

from chassis.core.config import Settings
from chassis.engines.base import EngineConfig
from chassis.engines.profiles import claude, opencode_policy
from chassis.sessions.manager import SessionManager


class Recorder:
    def __init__(self, idle: float | None = 60.0) -> None:
        self.calls: list[tuple[str, str]] = []
        self.idle = idle

    def request(self, session_id: str, reason: str) -> None:
        self.calls.append((session_id, reason))

    def idle_seconds(self) -> float | None:
        return self.idle


def test_a_close_asks_for_an_extraction(client: TestClient, manager: SessionManager) -> None:
    recorder = Recorder()
    manager.attach_extraction(recorder)
    sid = create_session(client)["run_id"]

    assert client.post(f"/api/sessions/{sid}/close").status_code in (200, 204)

    assert recorder.calls == [(sid, "closed")]


def test_an_idle_orchestrator_is_extracted_and_a_busy_or_recent_one_is_not(
    client: TestClient, manager: SessionManager
) -> None:
    recorder = Recorder(idle=60.0)
    manager.attach_extraction(recorder)
    idle = create_session(client, kind="reasoning")["run_id"]
    recent = create_session(client, kind="reasoning")["run_id"]
    manager.get(idle).last_activity -= 3600

    client.portal.call(manager.stop_idle)  # type: ignore[union-attr]

    assert recorder.calls == [(idle, "idle")]
    assert recent not in [c[0] for c in recorder.calls]
    assert manager.get(idle).is_live()  # extraction never stops an orchestrator


def test_extraction_off_asks_for_nothing(client: TestClient, manager: SessionManager) -> None:
    recorder = Recorder(idle=None)
    manager.attach_extraction(recorder)
    sid = create_session(client, kind="reasoning")["run_id"]
    manager.get(sid).last_activity -= 3600

    client.portal.call(manager.stop_idle)  # type: ignore[union-attr]

    assert recorder.calls == []


def test_the_headless_session_has_no_tools_no_run_and_is_no_worker(
    client: TestClient, manager: SessionManager, fake_engine: FakeEngine, settings: Settings
) -> None:
    before = (
        sorted(p.name for p in settings.runs_dir.glob("*")) if settings.runs_dir.exists() else []
    )

    session = client.portal.call(  # type: ignore[union-attr]
        manager.open_headless, "deepseek", "deepseek-v4-flash", settings.root
    )

    config: EngineConfig = fake_engine.start_calls[-1]
    assert session is fake_engine.sessions[-1]
    assert (config.no_tools, config.write_roots, config.mcp_servers) == (True, (), {})
    assert config.context_block is None and config.permission_mode == "default"
    assert "chassis-mem" in config.disabled_mcp and config.kind == "extraction"
    after = (
        sorted(p.name for p in settings.runs_dir.glob("*")) if settings.runs_dir.exists() else []
    )
    assert after == before
    assert manager.live_sessions() == [] and manager.maybe_get("extraction") is None
    assert client.get("/api/runs").json() == []


def test_the_harness_policies_deny_every_tool_of_a_session_without_tools() -> None:
    config = EngineConfig(cwd=Path("."), model="m", permission_mode="default", no_tools=True)

    rules = claude.permission_rules(config)
    assert rules == {"deny": list(claude.NO_TOOLS)}
    assert {"Bash", "Edit", "Write", "Read", "mcp__chassis", "mcp__chassis-mem"} <= set(
        rules["deny"]
    )
    assert opencode_policy.permission_rules("default", None, no_tools=True) == {"*": "deny"}
    document = json.loads(opencode_policy.config_content("default", None, no_tools=True))
    assert document["permission"] == {"*": "deny"}


def test_a_worker_stopped_for_idling_asks_for_an_extraction(
    client: TestClient, manager: SessionManager
) -> None:
    from chassis.sessions.constants import IDLE_STOP_S

    recorder = Recorder(idle=None)
    manager.attach_extraction(recorder)
    sid = create_session(client, kind="worker")["run_id"]
    manager.get(sid).last_activity -= IDLE_STOP_S + 1

    client.portal.call(manager.stop_idle)  # type: ignore[union-attr]

    assert recorder.calls == [(sid, "idle")]


def test_manager_is_worker_is_true_only_for_worker_sessions(
    client: TestClient, manager: SessionManager
) -> None:
    worker = create_session(client, kind="worker")["run_id"]
    reasoning = create_session(client, kind="reasoning")["run_id"]

    assert manager.is_worker(worker) is True
    assert manager.is_worker(reasoning) is False
    assert manager.is_worker("S-unknown") is False
