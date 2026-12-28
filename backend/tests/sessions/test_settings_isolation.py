"""The manager flags a session isolated exactly when its connection has its own base URL."""

from __future__ import annotations

from pathlib import Path

from fake_engine import FakeEngine
from fastapi.testclient import TestClient


def post(client: TestClient, body: dict):
    return client.post("/api/sessions", json=body)


def test_a_base_url_profile_is_isolated_and_claude_pro_is_not(
    client: TestClient, fake_engine: FakeEngine, settings, tmp_path: Path
) -> None:
    first = post(
        client,
        {"kind": "reasoning", "connection": "deepseek", "model": "deepseek-v4-flash"},
    )
    assert first.status_code == 200, first.text
    config = fake_engine.start_calls[-1]
    assert config.isolate_settings is True
    assert config.settings_dir is not None
    assert Path(config.settings_dir).is_relative_to(settings.state_dir)

    second = post(
        client, {"kind": "reasoning", "connection": "claude-pro", "model": "claude-sonnet-5-5"}
    )
    assert second.status_code == 200, second.text
    assert fake_engine.start_calls[-1].isolate_settings is False


def test_starting_the_manager_clears_leftover_flag_settings(
    tmp_path: Path, settings, catalog
) -> None:
    from chassis.runs.registry import RunRegistry
    from chassis.sessions.manager import SessionManager

    runs = settings.runs_dir
    (runs.parent / "settings").mkdir(parents=True, exist_ok=True)
    stale = runs.parent / "settings" / "settings-S-0.json"
    stale.write_text(
        '{"env": {"ANTHROPIC_AUTH_TOKEN": "from-a-killed-server"}}', encoding="utf-8", newline="\n"
    )

    SessionManager(registry=RunRegistry(runs), catalog=catalog, cwd=settings.root, engine=None)
    assert not stale.exists()
