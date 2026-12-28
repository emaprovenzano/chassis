"""Enriched memory history and undo endpoint against a temp git repo."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.memory.staging import StagingQueue

TOKEN = "undo-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8767


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(meta: Path, rel: str, text: str, message: str) -> str:
    (meta / rel).parent.mkdir(parents=True, exist_ok=True)
    (meta / rel).write_text(text, encoding="utf-8", newline="\n")
    git(meta, "add", ".")
    git(meta, "commit", "-q", "-m", message)
    return git(meta, "rev-parse", "HEAD")


@pytest.fixture()
def meta(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    meta = root / "proj-notes"
    meta.mkdir(parents=True)
    git(meta, "init", "-q", "-b", "main")
    git(meta, "config", "user.name", "t")
    git(meta, "config", "user.email", "t@t")
    (root / ".chassis").mkdir()
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-undo-001"\n', encoding="utf-8", newline="\n"
    )
    commit(meta, "README.md", "hi\n", "init")
    return meta


@pytest.fixture()
def client(meta: Path) -> TestClient:
    settings = Settings(
        root=meta.parent, port=PORT, token=TOKEN, meta_dir=meta,
        state_dir=meta.parent / ".chassis",
    )  # fmt: skip
    return TestClient(create_app(settings), headers=AUTH, base_url=f"http://127.0.0.1:{PORT}")


def staging_of(meta: Path) -> StagingQueue:
    return StagingQueue(meta.parent / ".chassis" / "staging.sqlite")


def hist(client: TestClient) -> list[dict]:
    return client.get("/api/memory/history").json()


def undo(client: TestClient, sha: str):
    return client.post(f"/api/memory/history/{sha}/undo")


def test_history_flags_notes_and_undo_roundtrip(client: TestClient, meta: Path) -> None:
    queue = staging_of(meta)
    note = queue.add("a fact", source="api")
    sha = commit(meta, "memory/topics/a.md", "- a [stated]\n", "memory: write topics/a.md")
    queue.mark(note, "flushed", None, sha)

    entry = hist(client)[0]
    assert entry["undoable"] is True and entry["reverted_by"] is None
    assert entry["notes"] == [note]

    res = undo(client, sha[:8])
    assert res.status_code == 201
    body = res.json()
    assert body["reverted"] == sha and body["files"] == ["memory/topics/a.md"]
    assert not (meta / "memory/topics/a.md").exists()
    assert git(meta, "status", "--porcelain") == ""
    assert git(meta, "rev-parse", "HEAD") == body["sha"]
    assert git(meta, "rev-list", "--count", f"{sha}..HEAD") == "1"

    rows = {r["id"]: r for r in queue.list()}
    assert rows[note]["reason"] == "undone" and rows[note]["status"] == "flushed"
    assert queue.pending() == []

    commits = hist(client)
    assert commits[0]["sha"] == body["sha"] and commits[0]["undoable"] is False
    by_sha = {c["sha"]: c for c in commits}
    assert by_sha[sha]["reverted_by"] == body["sha"] and by_sha[sha]["undoable"] is False

    again = undo(client, sha)
    assert again.status_code == 409 and again.json()["code"] == "already_reverted"
    rev = undo(client, body["sha"])
    assert rev.status_code == 409 and rev.json()["code"] == "not_undoable"


def test_non_memory_and_mixed_commits_not_undoable(client: TestClient, meta: Path) -> None:
    (meta / "memory").mkdir()
    (meta / "other.txt").write_text("x", encoding="utf-8", newline="\n")
    (meta / "memory/m.md").write_text("- m [stated]\n", encoding="utf-8", newline="\n")
    git(meta, "add", ".")
    git(meta, "commit", "-q", "-m", "mixed")
    sha = git(meta, "rev-parse", "HEAD")

    assert hist(client)[0]["undoable"] is False
    res = undo(client, sha)
    assert res.status_code == 409 and res.json()["code"] == "not_undoable"
    assert undo(client, git(meta, "rev-parse", "HEAD~1")).status_code == 409


def test_merge_not_undoable(client: TestClient, meta: Path) -> None:
    git(meta, "checkout", "-q", "-b", "side")
    commit(meta, "memory/s.md", "- s [stated]\n", "side")
    git(meta, "checkout", "-q", "main")
    commit(meta, "memory/t.md", "- t [stated]\n", "main work")
    git(meta, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    merge = git(meta, "rev-parse", "HEAD")

    assert hist(client)[0]["sha"] == merge and hist(client)[0]["undoable"] is False
    assert undo(client, merge).json()["code"] == "not_undoable"


def test_dirty_files_rejected(client: TestClient, meta: Path) -> None:
    sha = commit(meta, "memory/a.md", "- a [stated]\n", "memory: a")
    (meta / "memory/a.md").write_text(
        "- a [stated]\n- api_key: Sup3rSecretValue99\n", encoding="utf-8", newline="\n"
    )

    res = undo(client, sha)
    assert res.status_code == 409 and res.json()["code"] == "dirty"
    assert git(meta, "rev-parse", "HEAD") == sha


def test_conflict_leaves_repo_clean(client: TestClient, meta: Path) -> None:
    first = commit(meta, "memory/a.md", "- one [stated]\n", "memory: one")
    commit(meta, "memory/a.md", "- two [stated]\n", "memory: two")
    head = git(meta, "rev-parse", "HEAD")

    res = undo(client, first)
    assert res.status_code == 409 and res.json()["code"] == "conflict"
    assert "memory/a.md" in res.json()["detail"]
    assert git(meta, "status", "--porcelain") == ""
    assert git(meta, "rev-parse", "HEAD") == head
    assert not (meta / ".git" / "REVERT_HEAD").exists()


def test_undo_survives_a_later_write_to_another_file(client: TestClient, meta: Path) -> None:
    from chassis.memory.service import MemoryStack

    table = (
        "---\nname: index\ntype: reference\ndescription: index\nupdated: 2026-11-01\n---\n"
        "| file | description | updated |\n|---|---|---|\n"
    )
    (meta / "memory").mkdir(exist_ok=True)
    commit(meta, "memory/MEMORY.md", table, "init index")
    stack = MemoryStack.create(meta, meta.parent / ".chassis" / "staging.sqlite", None)
    first = stack.store.write("areas/a.md", "## S\n- a [stated]\n")
    stack.store.write("areas/b.md", "## S\n- b [stated]\n")

    res = undo(client, first["sha"])

    assert res.status_code == 201
    assert not (meta / "memory/areas/a.md").exists()
    assert (meta / "memory/areas/b.md").is_file()
    index = (meta / "memory/MEMORY.md").read_text(encoding="utf-8")
    assert "`areas/b.md`" in index and "`areas/a.md`" not in index
    body = git(meta, "log", "-1", "--format=%B")
    assert f"This reverts commit {first['sha']}." in body
    by_sha = {c["sha"]: c for c in hist(client)}
    assert by_sha[first["sha"]]["reverted_by"] == res.json()["sha"]


def test_undo_captures_an_outside_edit_first(client: TestClient, meta: Path) -> None:
    baseline = "## S\n" + "".join(f"- f{i} [stated]\n" for i in range(6))
    commit(meta, "memory/a.md", baseline, "memory: base")
    sha = commit(meta, "memory/a.md", baseline + "- added [stated]\n", "memory: add line")
    edited = baseline.replace("- f0 [stated]", "- edited [stated]") + "- added [stated]\n"
    (meta / "memory/a.md").write_text(edited, encoding="utf-8", newline="\n")

    res = undo(client, sha)

    assert res.status_code == 201
    text = (meta / "memory/a.md").read_text(encoding="utf-8")
    assert "- edited [stated]" in text and "- added [stated]" not in text
    assert git(meta, "status", "--porcelain") == ""


@pytest.mark.parametrize("sha", ["--help", "-n1", "main", "HEAD", "abc", "0" * 40, "zzzz"])
def test_bad_shas_are_400(client: TestClient, sha: str) -> None:
    assert undo(client, sha).status_code == 400


def test_off_branch_commit_rejected(client: TestClient, meta: Path) -> None:
    git(meta, "checkout", "-q", "-b", "side")
    sha = commit(meta, "memory/s.md", "- s [stated]\n", "side")
    git(meta, "checkout", "-q", "main")

    assert undo(client, sha).status_code == 400


def test_undo_with_only_the_index_conflict_commits_without_reindex(meta: Path) -> None:
    from chassis.memory import history

    commit(meta, "memory/MEMORY.md", "| file | description |\n", "memory: index base")
    (meta / "memory/a.md").write_text("- a [stated]\n", encoding="utf-8", newline="\n")
    (meta / "memory/MEMORY.md").write_text(
        "| file | description |\n| a | one |\n", encoding="utf-8", newline="\n"
    )
    git(meta, "add", ".")
    git(meta, "commit", "-q", "-m", "memory: add row a")
    first = git(meta, "rev-parse", "HEAD")
    commit(
        meta, "memory/MEMORY.md", "| file | description |\n| a | two |\n", "memory: change row a"
    )

    result = history.undo(meta, first, meta.parent / ".chassis" / "memory.lock", reindex=None)

    assert result["reverted"] == first
    assert not (meta / "memory/a.md").exists()
    assert git(meta, "status", "--porcelain") == ""
    assert git(meta, "rev-parse", "HEAD") == result["sha"]
    assert git(meta, "log", "-1", "--format=%s").startswith('Revert "memory: add row a"')
    assert "| a | two |" in (meta / "memory/MEMORY.md").read_text(encoding="utf-8")
