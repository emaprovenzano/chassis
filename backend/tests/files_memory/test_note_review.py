"""Apply, edit, reject and bulk apply of staged notes, against a temp meta repo."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.memory.staging import StagingQueue

TOKEN = "review-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8768
TAG = "(log:2026-11-13)"
INDEX = (
    "---\nname: index\ntype: reference\ndescription: the index\nupdated: 2026-11-01\n---\n"
    "| file | description | updated |\n|---|---|---|\n"
    "| [[ops]] `topics/ops.md` | how to run it | 2026-11-01 |\n"
)
OPS = (
    "---\nname: ops\ntype: reference\ndescription: how to run it\nupdated: 2026-11-01\n---\n"
    "- a [stated]\n"
)


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def meta(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    meta = root / "proj-notes"
    (meta / "memory/topics").mkdir(parents=True)
    git(meta, "init", "-q", "-b", "main")
    git(meta, "config", "user.name", "t")
    git(meta, "config", "user.email", "t@t")
    (meta / "memory/MEMORY.md").write_text(INDEX, encoding="utf-8", newline="\n")
    (meta / "memory/topics/ops.md").write_text(OPS, encoding="utf-8", newline="\n")
    (root / ".chassis").mkdir()
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-note-0001"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "add", ".")
    git(meta, "commit", "-q", "-m", "init")
    return meta


@pytest.fixture()
def client(meta: Path) -> TestClient:
    settings = Settings(
        root=meta.parent, port=PORT, token=TOKEN, meta_dir=meta,
        state_dir=meta.parent / ".chassis",
    )  # fmt: skip
    return TestClient(create_app(settings), headers=AUTH, base_url=f"http://127.0.0.1:{PORT}")


@pytest.fixture()
def queue(meta: Path) -> StagingQueue:
    return StagingQueue(meta.parent / ".chassis" / "staging.sqlite")


def note(queue: StagingQueue, text: str, kind: str = "remember", target: str | None = None) -> int:
    return queue.add(text, kind, target, source="extraction/S-1", session_id="S-1")


def apply(client: TestClient, note_id: int, **body: str):
    return client.post(f"/api/memory/staging/{note_id}/apply", json=body or None)


def test_apply_appends_to_the_target_with_provenance(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    nid = note(queue, f"The server restarts to load new code {TAG}", "update", "topics/ops.md")

    res = apply(client, nid)

    assert res.status_code == 200 and res.json()["status"] == "flushed"
    assert f"- The server restarts to load new code {TAG}" in (
        meta / "memory/topics/ops.md"
    ).read_text(encoding="utf-8")
    body = git(meta, "log", "-1", "--format=%B")
    assert "Chassis-Source: ui" in body and "Chassis-Origin: extraction/S-1" in body
    row = queue.get(nid)
    assert row["status"] == "flushed" and row["commit_sha"] == res.json()["commit"]
    history = client.get("/api/memory/history").json()
    assert history[0]["source"] == "ui" and history[0]["origin"] == "extraction/S-1"
    assert history[0]["notes"] == [nid]


def test_a_note_without_a_file_goes_to_the_inbox_and_the_index(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    first = note(queue, f"First fact {TAG}")
    second = note(queue, f"Second fact {TAG}", "update", "topics/missing.md")

    assert apply(client, first).status_code == 200
    assert apply(client, second).status_code == 200

    inbox = (meta / "memory/_inbox/extraction.md").read_text(encoding="utf-8")
    assert f"- First fact {TAG}" in inbox and f"- Second fact {TAG}" in inbox
    assert "`_inbox/extraction.md`" in (meta / "memory/MEMORY.md").read_text(encoding="utf-8")


def test_edit_then_apply_uses_the_new_text_and_target(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    nid = note(queue, f"Wrong wording {TAG}")

    res = apply(client, nid, text=f"Better wording {TAG}", target="topics/ops.md")

    assert res.status_code == 200
    ops = (meta / "memory/topics/ops.md").read_text(encoding="utf-8")
    assert f"Better wording {TAG}" in ops and "Wrong wording" not in ops


def test_a_refused_edit_keeps_the_note_pending(client: TestClient, queue: StagingQueue) -> None:
    nid = note(queue, f"Fine {TAG}", "update", "topics/ops.md")

    res = apply(client, nid, text="token: Sup3rSecretValue99")

    assert res.status_code == 400 and res.json()["detail"] == "rejected:secret"
    assert queue.get(nid)["status"] == "pending"


def test_reject_keeps_the_reason_and_cannot_be_applied(
    client: TestClient, queue: StagingQueue
) -> None:
    nid = note(queue, f"Nope {TAG}")

    res = client.post(f"/api/memory/staging/{nid}/reject", json={"reason": "duplicate"})

    assert res.status_code == 200
    assert queue.get(nid)["status"] == "rejected" and queue.get(nid)["reason"] == "duplicate"
    assert apply(client, nid).status_code == 409
    assert apply(client, 999).status_code == 404


def test_apply_twice_is_refused(client: TestClient, queue: StagingQueue) -> None:
    nid = note(queue, f"Once {TAG}", "update", "topics/ops.md")
    assert apply(client, nid).status_code == 200
    assert apply(client, nid).status_code == 409


def test_undo_of_an_applied_note_reopens_it(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    nid = note(queue, f"Again {TAG}", "update", "topics/ops.md")
    sha = apply(client, nid).json()["commit"]
    assert client.post(f"/api/memory/history/{sha}/undo").status_code == 201
    assert "Again" not in (meta / "memory/topics/ops.md").read_text(encoding="utf-8")
    assert queue.get(nid)["reason"] == "undone"

    res = apply(client, nid)

    assert res.status_code == 200
    assert f"Again {TAG}" in (meta / "memory/topics/ops.md").read_text(encoding="utf-8")
    assert queue.get(nid)["reason"] is None


def test_forget_removes_the_matching_line(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    nid = note(queue, "- a [stated]", "forget", "topics/ops.md")

    assert apply(client, nid).status_code == 200
    assert "- a [stated]" not in (meta / "memory/topics/ops.md").read_text(encoding="utf-8")
    assert apply(client, note(queue, "x", "forget")).status_code == 400


def test_apply_todo_note_makes_a_next_p2_item_and_records_the_sha(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    nid = note(queue, "Add pagination to GET /items", "update", "todo.md")

    res = apply(client, nid)

    assert res.status_code == 200
    sha = res.json()["commit"]
    assert sha == git(meta, "rev-parse", "HEAD")
    todo = (meta / "memory/todo.md").read_text(encoding="utf-8")
    assert "## Next" in todo
    assert "- [P2] add-pagination-to-get-items Add pagination to GET /items (log:" in todo
    assert queue.get(nid)["commit_sha"] == sha
    assert "Chassis-Origin: extraction/S-1" in git(meta, "log", "-1", "--format=%B")


def test_bulk_apply_takes_one_session_and_reports_failures(
    client: TestClient, queue: StagingQueue, meta: Path
) -> None:
    one = note(queue, f"One {TAG}", "update", "topics/ops.md")
    two = note(queue, f"Two {TAG}")
    gone = note(queue, "gone line", "forget", "topics/ops.md")
    other = queue.add(f"Other {TAG}", source="extraction/S-2", session_id="S-2")

    res = client.post("/api/memory/staging/apply-session", json={"session_id": "S-1"})

    assert res.status_code == 200
    assert res.json() == {"applied": [one, two], "failed": [{"id": gone, "code": "not_found"}]}
    assert queue.get(other)["status"] == "pending" and queue.get(gone)["status"] == "pending"
