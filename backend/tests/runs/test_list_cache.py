from __future__ import annotations

import json
from pathlib import Path

from chassis.runs import tail as tail_mod
from chassis.runs.registry import RunRegistry


def write_run(runs: Path, run_id: str, status: str = "done") -> None:
    runs.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_id": run_id, "task": "t", "kind": "session", "role": "reasoning",
        "connection": "claude-pro", "model": "sonnet", "cwd": str(runs),
        "status": status, "started_at": "2026-10-24T10:00:00+00:00",
        "ended_at": "2026-10-24T10:05:00+00:00", "pid": None, "tmux": None,
        "branch": None, "parent": None,
    }  # fmt: skip
    (runs / f"{run_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    (runs / f"{run_id}.jsonl").write_text(
        json.dumps({"type": "result", "total_cost_usd": 0.5, "num_turns": 2}) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def test_unchanged_runs_are_not_reparsed(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001")
    registry = RunRegistry(runs)
    assert registry.list()[0].cost_usd == 0.5

    reads = {"tail": 0}
    real = tail_mod.read_tail

    def counting(*args, **kwargs):  # noqa: ANN002, ANN003
        reads["tail"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(tail_mod, "read_tail", counting)
    monkeypatch.setattr(
        RunRegistry, "_load_meta", lambda *a, **k: (_ for _ in ()).throw(AssertionError("reparsed"))
    )
    for _ in range(3):
        assert registry.list()[0].cost_usd == 0.5
    assert reads["tail"] == 0


def test_a_changed_log_is_read_again_and_removed_runs_leave_the_cache(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001")
    registry = RunRegistry(runs)
    registry.list()
    log = runs / "20261024-100000-S-001.jsonl"
    log.write_text(
        log.read_text(encoding="utf-8")
        + json.dumps({"type": "result", "total_cost_usd": 0.9})
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    assert registry.list()[0].cost_usd == 0.9
    (runs / "20261024-100000-S-001.meta.json").unlink()
    assert registry.list() == []
    assert not registry._meta_cache and not registry._tail_cache


def test_runs_version_is_stable_while_nothing_changes(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001", status="running")
    registry = RunRegistry(runs)

    registry.list()
    first = registry.runs_version()
    registry.list()

    assert registry.runs_version() == first


def test_runs_version_changes_when_a_run_appears(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001")
    registry = RunRegistry(runs)
    registry.list()
    before = registry.runs_version()

    write_run(runs, "20261024-110000-S-002")
    registry.list()

    assert registry.runs_version() != before


def test_runs_version_follows_a_live_run_log(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001", status="running")
    registry = RunRegistry(runs)
    registry.list()
    before = registry.runs_version()

    log = runs / "20261024-100000-S-001.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "text", "text": "still working"}) + "\n")
    registry.list()

    assert registry.runs_version() != before


def test_runs_version_ignores_the_log_of_a_finished_run(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_run(runs, "20261024-100000-S-001", status="done")
    registry = RunRegistry(runs)
    registry.list()
    before = registry.runs_version()

    log = runs / "20261024-100000-S-001.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "text", "text": "late line"}) + "\n")
    registry.list()

    assert registry.runs_version() == before
