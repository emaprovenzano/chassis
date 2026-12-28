"""``/api/todos``: the board for the UI and the session references saved on a todo."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings

TOKEN = "todo-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8767
TODO = """---
name: todo
type: project
description: Open work
updated: 2026-10-23
---
## Doing

## Next
- [P2] later Later thing See: areas/f1.md#Next (log:2026-10-22)
- [P1] first First thing (log:2026-10-22)

## Done
- 2026-10-21 old Old thing (log:2026-10-20)
"""


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    meta = tmp_path / "proj-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-todo-api1"\n', encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "todo.md").write_text(TODO, encoding="utf-8", newline="\n")
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", ".")
    git(meta, "commit", "-qm", "init")
    settings = Settings(root=tmp_path, port=PORT, token=TOKEN, meta_dir=meta)
    return TestClient(create_app(settings), headers=AUTH, base_url=f"http://127.0.0.1:{PORT}")


def test_lists_the_whole_board(client: TestClient) -> None:
    body = client.get("/api/todos").json()

    assert [i["id"] for i in body["next"]] == ["first", "later"]
    assert body["next"][1]["see"] == "areas/f1.md#Next"
    assert body["next"][1]["title"] == "Later thing"
    assert body["doing"] == []
    assert body["done"][0]["id"] == "old"
    assert body["next_total"] == 2


def test_first_session_moves_the_todo_to_doing(client: TestClient) -> None:
    reply = client.post("/api/todos/first/sessions", json={"run_id": "S-1"})
    assert reply.status_code == 200
    assert reply.json()["status"] == "doing"
    again = client.post("/api/todos/first/sessions", json={"run_id": "S-2"})
    assert again.json()["sessions"] == ["S-1", "S-2"]
    repeat = client.post("/api/todos/first/sessions", json={"run_id": "S-2"})
    assert repeat.json()["sessions"] == ["S-1", "S-2"]

    body = client.get("/api/todos").json()
    assert [i["id"] for i in body["doing"]] == ["first"]
    assert body["doing"][0]["sessions"] == ["S-1", "S-2"]
    assert [i["id"] for i in body["next"]] == ["later"]


def test_unknown_todo_is_404_and_bad_run_id_400(client: TestClient) -> None:
    assert client.post("/api/todos/nope/sessions", json={"run_id": "S-1"}).status_code == 404
    assert client.post("/api/todos/first/sessions", json={"run_id": "a b"}).status_code == 400
    assert client.post("/api/todos/old/sessions", json={"run_id": "S-1"}).status_code == 400
