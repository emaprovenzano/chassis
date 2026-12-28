"""Deleting sessions: trash, pin, restore; close stays a separate action."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from session_helpers import create_session, wait_status

from chassis.core.config import Settings
from chassis.external.sessions import ExternalSessions
from chassis.external.transcript import encode_root
from chassis.runs.registry import RunRegistry


def url(path: str) -> str:
    return f"/api{path}"


def run_files(settings: Settings, session_id: str) -> list[str]:
    return sorted(p.name for p in settings.runs_dir.glob(f"{session_id}.*"))


def test_delete_closes_a_live_session_and_moves_its_files_to_the_trash(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")
    assert run_files(settings, session_id)

    response = client.delete(url(f"/sessions/{session_id}"))

    assert response.status_code == 200
    assert response.json() == {"status": "trashed", "session_id": session_id}
    assert run_files(settings, session_id) == []
    assert (settings.state_dir / "trash" / session_id / f"{session_id}.meta.json").exists()
    assert session_id not in {run["run_id"] for run in client.get(url("/runs")).json()}
    assert client.get(url(f"/sessions/{session_id}/history")).status_code == 404


def test_close_is_a_separate_action_and_keeps_the_session_listed(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    assert client.post(url(f"/sessions/{session_id}/close")).status_code == 200

    assert wait_status(client, session_id, "done")["status"] == "done"
    assert run_files(settings, session_id)


def test_pinned_sessions_are_not_deleted_until_unpinned(
    client: TestClient, settings: Settings
) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    pinned = client.post(url(f"/sessions/{session_id}/pin"), json={"pinned": True})
    assert pinned.status_code == 200
    assert pinned.json()["pinned"] is True
    assert client.delete(url(f"/sessions/{session_id}")).status_code == 409
    assert run_files(settings, session_id)

    client.post(url(f"/sessions/{session_id}/pin"), json={"pinned": False})
    assert client.delete(url(f"/sessions/{session_id}")).status_code == 200


def test_trash_lists_restores_and_empties(client: TestClient, settings: Settings) -> None:
    first = create_session(client)["run_id"]
    second = create_session(client)["run_id"]
    for session_id in (first, second):
        wait_status(client, session_id, "idle")
        assert client.delete(url(f"/sessions/{session_id}")).status_code == 200

    listing = client.get(url("/trash")).json()
    assert {item["run_id"] for item in listing} == {first, second}

    restored = client.post(url(f"/trash/{first}/restore"))
    assert restored.status_code == 200
    assert run_files(settings, first)
    assert first in {run["run_id"] for run in client.get(url("/runs")).json()}
    assert client.post(url(f"/trash/{first}/restore")).status_code == 404

    assert client.delete(url("/trash")).json() == {"deleted": 1}
    assert client.get(url("/trash")).json() == []


def test_trash_purges_only_the_chosen_runs_for_good(client: TestClient, settings: Settings) -> None:
    first = create_session(client)["run_id"]
    second = create_session(client)["run_id"]
    for session_id in (first, second):
        wait_status(client, session_id, "idle")
        assert client.delete(url(f"/sessions/{session_id}")).status_code == 200

    response = client.post(url("/trash/purge"), json={"run_ids": [first, "ghost"]})

    assert response.status_code == 200
    assert response.json() == {"deleted": 1}
    assert not (settings.state_dir / "trash" / first).exists()
    assert (settings.state_dir / "trash" / second).exists()
    assert [item["run_id"] for item in client.get(url("/trash")).json()] == [second]
    # a purged run cannot come back
    assert client.post(url(f"/trash/{first}/restore")).status_code == 404


def test_purge_rejects_malformed_ids(client: TestClient) -> None:
    response = client.post(url("/trash/purge"), json={"run_ids": ["../etc"]})
    assert response.status_code == 400


def test_unknown_session_is_404(client: TestClient) -> None:
    assert client.delete(url("/sessions/S-nope")).status_code == 404
    assert client.post(url("/sessions/S-nope/pin"), json={"pinned": True}).status_code == 404


def test_archive_closes_an_open_session_and_refuses_one_in_a_turn(
    client: TestClient, settings: Settings
) -> None:
    """Archivia moves a session to Recenti; an open idle one is closed first."""
    from session_helpers import decide, send, wait_until

    busy = create_session(client)["run_id"]
    wait_status(client, busy, "idle")
    send(client, busy, "tool")
    wait_status(client, busy, "waiting_approval")
    assert client.post(url(f"/sessions/{busy}/archive")).status_code == 409
    pending = wait_until(lambda: client.get(url(f"/sessions/{busy}/approvals")).json() or None)
    decide(client, busy, pending[0]["approval_id"], "allow")
    wait_status(client, busy, "idle")

    archived = client.post(url(f"/sessions/{busy}/archive"))
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived"] is True
    assert wait_status(client, busy, "done")["archived"] is True
    assert run_files(settings, busy)  # archived, not deleted
    listed = {run["run_id"]: run for run in client.get(url("/runs")).json()}
    assert listed[busy]["archived"] is True and listed[busy]["last_active_at"]

    assert client.post(url("/sessions/S-nope/archive")).status_code == 404


# -- a run id names one folder inside the trash, never the state dir --


def test_run_ids_are_never_only_dots() -> None:
    registry = RunRegistry(Path("/nonexistent/runs"))
    for run_id in (".", ".."):
        with pytest.raises(ValueError):
            registry._check_run_id(run_id)
    for run_id in ("a", "S-1", "a.b-c_d", "..."):
        registry._check_run_id(run_id)


def test_purge_refuses_to_walk_out_of_the_trash(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")
    client.post(url(f"/sessions/{session_id}/pin"), json={"pinned": True})
    registry = RunRegistry(settings.runs_dir)

    with pytest.raises(ValueError):
        registry.purge([".."])
    response = client.post(url("/trash/purge"), json={"run_ids": [".."]})

    assert response.status_code == 400
    assert settings.state_dir.is_dir()
    assert run_files(settings, session_id)
    assert client.get(url("/trash")).json() == []


def test_restore_refuses_dot_ids_and_moves_nothing(client: TestClient, settings: Settings) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")
    assert client.delete(url(f"/sessions/{session_id}")).status_code == 200
    registry = RunRegistry(settings.runs_dir)
    trash = settings.state_dir / "trash"
    before = sorted(trash.iterdir())

    for run_id in (".", ".."):
        with pytest.raises(ValueError):
            registry.restore(run_id)

    assert sorted(trash.iterdir()) == before
    assert [item["run_id"] for item in registry.list_trash()] == [session_id]
    assert run_files(settings, session_id) == []


def test_a_symlink_in_the_trash_is_never_followed(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")
    assert client.delete(url(f"/sessions/{session_id}")).status_code == 200
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    trash = settings.state_dir / "trash"
    link = trash / "S-link"
    link.symlink_to(outside, target_is_directory=True)
    registry = RunRegistry(settings.runs_dir)

    with pytest.raises(ValueError):
        registry.restore("S-link")
    with pytest.raises(ValueError):
        registry.purge(["S-link"])
    assert client.post(url("/trash/purge"), json={"run_ids": ["S-link"]}).status_code == 400
    assert registry.empty_trash() == 1  # only the real trashed run
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert link.is_symlink()


OUTSIDE_ONE = "66666666-6666-4666-8666-666666666666"
OUTSIDE_TWO = "77777777-7777-4777-8777-777777777777"


def outside_world(tmp_path: Path) -> tuple[dict[str, Any], ExternalSessions, RunRegistry]:
    root = tmp_path / "project"
    root.mkdir()
    runs = root / ".chassis" / "runs"
    runs.mkdir(parents=True)
    claude = tmp_path / "claude"
    transcripts = claude / "projects" / encode_root(root.resolve())
    transcripts.mkdir(parents=True)
    state = root / ".chassis"
    external = ExternalSessions(
        root,
        claude,
        runs,
        hidden_file=state / "external-hidden.json",
        forgotten_file=state / "external-forgotten.json",
    )
    registry = RunRegistry(runs, external=external)
    return {"root": root, "runs": runs, "transcripts": transcripts}, external, registry


def write_chassis_run(world: dict[str, Any], run_id: str, *, engine_session_id: str) -> Path:
    meta = {
        "run_id": run_id,
        "task": "Lead",
        "title": "Lead",
        "kind": "session",
        "connection": "deepseek",
        "model": "deepseek-v4-flash",
        "cwd": str(world["root"]),
        "status": "done",
        "started_at": "2026-10-20T09:00:00+00:00",
        "engine_session_id": engine_session_id,
    }
    path = world["runs"] / f"{run_id}.meta.json"
    path.write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    transcript = world["transcripts"] / f"{engine_session_id}.jsonl"
    transcript.write_text(
        json.dumps(
            {
                "type": "user",
                "timestamp": "2026-10-20T10:00:00.000Z",
                "message": {"role": "user", "content": "hello"},
            }
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return transcript


def test_purging_a_chassis_run_forgets_its_claude_code_transcript(tmp_path: Path) -> None:
    world, external, registry = outside_world(tmp_path)
    transcript = write_chassis_run(world, "S-1", engine_session_id=OUTSIDE_ONE)

    assert registry.delete("S-1") == "trashed"
    assert registry.purge(["S-1"]) == 1

    assert external.list() == []
    assert f"cc-{OUTSIDE_ONE}" not in {run.run_id for run in registry.list()}
    assert transcript.exists()


def test_emptying_the_trash_forgets_every_engine_session_and_hidden_sid(
    tmp_path: Path,
) -> None:
    world, external, registry = outside_world(tmp_path)
    chassis_transcript = write_chassis_run(world, "S-1", engine_session_id=OUTSIDE_ONE)
    outside_transcript = world["transcripts"] / f"{OUTSIDE_TWO}.jsonl"
    outside_transcript.write_text(
        json.dumps(
            {
                "type": "user",
                "timestamp": "2026-10-20T10:00:00.000Z",
                "message": {"role": "user", "content": "outside"},
            }
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    external.hide(f"cc-{OUTSIDE_TWO}")
    assert registry.delete("S-1") == "trashed"

    assert registry.empty_trash() == 2

    assert registry.list_trash() == []
    assert external.list() == []
    assert chassis_transcript.exists() and outside_transcript.exists()


def write_outside_transcript(world: dict[str, Any], sid: str) -> None:
    (world["transcripts"] / f"{sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "user",
                "timestamp": "2026-10-20T10:00:00.000Z",
                "message": {"role": "user", "content": "outside"},
            }
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


def test_purging_a_hidden_external_session_forgets_it(tmp_path: Path) -> None:
    world, external, registry = outside_world(tmp_path)
    write_outside_transcript(world, OUTSIDE_TWO)
    run_id = f"cc-{OUTSIDE_TWO}"
    external.hide(run_id)

    assert registry.purge([run_id]) == 1

    assert external.hidden_items() == []
    forgotten = json.loads(
        (world["root"] / ".chassis" / "external-forgotten.json").read_text(encoding="utf-8")
    )
    assert OUTSIDE_TWO in forgotten


def test_purging_a_visible_external_session_skips_it(tmp_path: Path) -> None:
    world, external, registry = outside_world(tmp_path)
    write_outside_transcript(world, OUTSIDE_TWO)
    run_id = f"cc-{OUTSIDE_TWO}"
    assert run_id in {session.run_id for session in external.list()}

    assert registry.purge([run_id]) == 0

    assert run_id in {session.run_id for session in external.list()}
