"""The model lists are refreshed in a background thread: a request never waits on an agent."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.facts import FactsCache
from chassis.connections.models_snapshot import ModelsSnapshot
from chassis.engines.probe import HarnessFacts
from facts_helpers import facts_answer

# The suite runs the refresh inline (conftest); these tests need the real one.
REAL_BACKGROUND = ConnectionCatalog.refresh_models_in_background

CONNECTIONS = (
    '[connections.oc]\nlabel = "OC"\nharness = "opencode"\nexecutable = "true"\nenabled = true\n'
)
GOOD = facts_answer([("x/y", "x/y"), ("x/z", "x/z")])


class SlowAgent:
    """The probe child: it answers only when the test lets it."""

    def __init__(self, answer: dict | None = None) -> None:
        self.release = threading.Event()
        self.calls = 0
        self.answer = GOOD if answer is None else answer

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        if request["harness"] != "opencode":
            return {"ok": False}
        self.calls += 1
        self.release.wait(5)
        return self.answer


def make(tmp_path: Path, runner: Any, snapshot: ModelsSnapshot | None = None) -> ConnectionCatalog:
    (tmp_path / "connections.toml").write_text(CONNECTIONS, encoding="utf-8", newline="\n")
    return ConnectionCatalog(
        tmp_path / "connections.toml",
        facts=FactsCache(runner=runner),
        models_snapshot=snapshot or ModelsSnapshot(tmp_path / "models_helper.json"),
    )


def oc(catalog: ConnectionCatalog) -> Any:
    return next(item for item in catalog.list() if item.id == "oc")


def wait_idle(catalog: ConnectionCatalog) -> None:
    deadline = time.monotonic() + 5
    while catalog._refreshing and time.monotonic() < deadline:  # noqa: SLF001
        time.sleep(0.01)
    assert not catalog._refreshing  # noqa: SLF001


def test_a_slow_agent_does_not_block_the_list(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(ConnectionCatalog, "refresh_models_in_background", REAL_BACKGROUND)
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    snapshot.record("oc", HarnessFacts.from_dict(facts_answer([("old/one", "old/one")])))
    agent = SlowAgent()
    catalog = make(tmp_path, agent, snapshot)

    started = time.monotonic()
    catalog.refresh_models_in_background()
    info = oc(catalog)
    took = time.monotonic() - started

    assert took < 1
    assert info.models_stale is False
    assert info.available_models == ["old/one"]
    agent.release.set()
    wait_idle(catalog)
    assert oc(catalog).available_models == ["x/y", "x/z"]


def test_reading_a_list_never_starts_a_check(tmp_path: Path, monkeypatch: Any) -> None:
    """No agent starts because a picker opened; only start, manual and update do."""
    calls: list[bool] = []
    monkeypatch.setattr(
        ConnectionCatalog,
        "refresh_models_in_background",
        lambda self: calls.append(True),
    )
    catalog = make(tmp_path, SlowAgent())

    oc(catalog)
    catalog.models("oc")
    catalog.available_models("oc")

    assert calls == []


def test_a_harness_refresh_asks_only_its_connections(tmp_path: Path) -> None:
    """The connections of the updated CLI are asked again; the others are left alone."""
    calls: list[str] = []

    def runner(request: dict[str, Any]) -> dict[str, Any]:
        calls.append(str(request["harness"]))
        return GOOD if request["harness"] == "opencode" else {"ok": False}

    catalog = make(tmp_path, runner)
    connections = (
        '[connections.oc]\nlabel = "OC"\nharness = "opencode"\nexecutable = "true"\n'
        "enabled = true\n\n"
        '[connections.other]\nlabel = "Other"\nharness = "codex"\n'
        'command = "true"\nenabled = true\n'
    )
    (tmp_path / "connections.toml").write_text(connections, encoding="utf-8", newline="\n")
    catalog.refresh()

    catalog.refresh_harness_models("opencode")

    assert calls == ["opencode"]


def test_a_new_list_bumps_the_version_the_events_carry(tmp_path: Path) -> None:
    agent = SlowAgent()
    agent.release.set()
    catalog = make(tmp_path, agent)
    before = catalog.models_version

    catalog.refresh_models()
    after_first = catalog.models_version
    catalog.refresh_models()

    assert after_first > before
    assert catalog.models_version == after_first  # same list: no change to announce


def test_only_one_refresh_runs_at_a_time(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(ConnectionCatalog, "refresh_models_in_background", REAL_BACKGROUND)
    agent = SlowAgent()
    catalog = make(tmp_path, agent)

    catalog.refresh_models_in_background()
    catalog.refresh_models_in_background()
    catalog.refresh_models_in_background()
    agent.release.set()
    wait_idle(catalog)

    assert agent.calls == 1


def test_a_failed_probe_keeps_the_last_good_list(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    good = SlowAgent()
    good.release.set()
    make(tmp_path, good, snapshot).refresh_models()

    bad = SlowAgent({"ok": False})
    bad.release.set()
    catalog = make(tmp_path, bad, snapshot)
    assert catalog.refresh_models() is False
    info = oc(catalog)
    assert info.available_models == ["x/y", "x/z"]
    assert info.models_stale is True

    facts = snapshot.facts("oc")
    assert facts is not None and [model for model, _ in facts.models] == ["x/y", "x/z"]


def test_a_failed_probe_is_not_cached() -> None:
    answers = [{"ok": False}, GOOD]
    cache = FactsCache(runner=lambda request: answers.pop(0))

    assert cache.get("oc", {}) is None
    assert cache.get("oc", {}) is not None
