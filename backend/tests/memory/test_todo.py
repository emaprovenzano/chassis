"""Todo board kept in memory/todo.md: list, add, move, prio, trimming, provenance."""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path

import pytest

from chassis.memory.repository import MemoryStore, StoreError
from chassis.memory.todo import DONE_KEEP, ID_RE, TodoBoard, item_id


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def board(tmp_path: Path) -> TodoBoard:
    meta = tmp_path / "x-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-todo01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    return TodoBoard(MemoryStore(meta))


def test_add_creates_file_and_lists_by_priority(board: TodoBoard) -> None:
    board.add("b", "Second thing", priority=3)
    board.add("a", "First thing", priority=1, see="areas/f1.md#Next")
    board.add("c", "Third thing", priority=2, status="doing")
    out = board.list(limit=1)
    assert [i["id"] for i in out["doing"]] == ["c"]
    assert [i["id"] for i in out["next"]] == ["a"]
    assert out["next_total"] == 2
    assert out["next"][0]["text"] == "First thing See: areas/f1.md#Next"
    assert out["done"] == []
    body = (board.store.memory_dir / "todo.md").read_text(encoding="utf-8")
    assert "- [P1] a First thing See: areas/f1.md#Next (log:" in body
    assert "updated: " + date.today().isoformat() in body
    assert git(board.store.meta_dir, "log", "--oneline").count("memory: write todo.md") == 3


def test_move_to_done_is_newest_first_and_trimmed(board: TodoBoard) -> None:
    for i in range(DONE_KEEP + 2):
        board.add(f"t{i}", f"Task {i}")
        board.move(f"t{i}", "done")
    out = board.list(done_limit=50)
    assert len(out["done"]) == DONE_KEEP
    assert out["done"][0]["id"] == f"t{DONE_KEEP + 1}"
    assert out["done"][0]["date"] == date.today().isoformat()
    assert out["next_total"] == 0
    with pytest.raises(StoreError) as err:
        board.move("t11", "next")
    assert err.value.code == "todo_done"


def test_move_and_prio_between_open_states(board: TodoBoard) -> None:
    board.add("x", "Work", priority=3)
    board.move("x", "doing")
    assert board.list()["doing"][0]["id"] == "x"
    board.prio("x", 1)
    assert board.list()["doing"][0]["priority"] == 1
    board.move("x", "next")
    assert board.list()["next"][0]["id"] == "x"


@pytest.mark.parametrize(
    ("call", "code"),
    [
        (lambda b: b.add("bad id", "t"), "bad_todo"),
        (lambda b: b.add("ok", ""), "bad_todo"),
        (lambda b: b.add("ok", "t", priority=9), "bad_todo"),
        (lambda b: b.add("ok", "t", status="done"), "bad_todo"),
        (lambda b: b.add("dup", "again"), "todo_exists"),
        (lambda b: b.move("nope", "done"), "todo_not_found"),
        (lambda b: b.prio("nope", 1), "todo_not_found"),
        (lambda b: b.move("dup", "weird"), "bad_todo"),
        (lambda b: b.add("sec", "password=abcdef123456"), "rejected:secret"),
    ],
)
def test_rejections(board: TodoBoard, call, code: str) -> None:  # type: ignore[no-untyped-def]
    board.add("dup", "Existing")
    with pytest.raises(StoreError) as err:
        call(board)
    assert err.value.code == code


def test_file_is_listed_in_its_own_group(board: TodoBoard) -> None:
    board.add("a", "Thing")
    entry = {e["path"]: e for e in board.store.list()}["todo.md"]
    assert entry["group"] == "todo"
    assert entry["type"] == "project"


def test_list_reports_repo_state(board: TodoBoard) -> None:
    root = board.store.meta_dir.parent
    for name, default in (("a-be", "main"), ("b-fe", "master")):
        repo = root / name
        repo.mkdir()
        git(repo, "init", "-q", "-b", default)
        git(repo, "config", "user.email", "t@t")
        git(repo, "config", "user.name", "t")
        (repo / "f").write_text("x", encoding="utf-8", newline="\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "first")
    (root / "a-be" / "g").write_text("y", encoding="utf-8", newline="\n")
    git(root / "b-fe", "checkout", "-qb", "feat/x")
    (root / "b-fe" / "h").write_text("z", encoding="utf-8", newline="\n")
    git(root / "b-fe", "add", "-A")
    git(root / "b-fe", "commit", "-qm", "wip")
    state = {r["repo"]: r for r in board.list()["repos"]}
    assert set(state) == {"a-be", "b-fe", "x-notes"}
    assert state["a-be"]["branch"] == "main"
    assert state["a-be"]["dirty"] == 1
    assert state["a-be"]["upstream"] is False
    assert state["a-be"]["unpushed"] is None
    assert state["b-fe"]["unmerged"] == ["feat/x"]
    assert state["b-fe"]["last"].endswith("wip")


def test_list_splits_title_see_and_sessions(board: TodoBoard) -> None:
    board.add("a", "Do it", priority=1, see="areas/f1.md#Next")
    item = board.list()["next"][0]
    assert item["title"] == "Do it"
    assert item["see"] == "areas/f1.md#Next"
    assert item["sessions"] == []


def test_add_session_moves_next_to_doing_once(board: TodoBoard) -> None:
    board.add("a", "Do it", see="areas/f1.md#Next")
    board.add("b", "Other")
    first = board.add_session("a", "S-1")
    assert first["status"] == "doing"
    assert first["sessions"] == ["S-1"]
    board.add_session("a", "S-2")
    board.add_session("a", "S-2")
    out = board.list()
    assert [i["id"] for i in out["doing"]] == ["a"]
    assert out["doing"][0]["sessions"] == ["S-1", "S-2"]
    assert out["doing"][0]["see"] == "areas/f1.md#Next"
    assert out["doing"][0]["title"] == "Do it"
    assert [i["id"] for i in out["next"]] == ["b"]


def test_add_session_keeps_provenance_and_order_in_doing(board: TodoBoard) -> None:
    board.add("a", "First", status="doing")
    board.add("b", "Second", status="doing")
    board.add_session("a", "S-1")
    text = (board.store.memory_dir / "todo.md").read_text(encoding="utf-8")
    assert "- [P2] a First Sessions: S-1 (log:" in text
    assert text.index("] a ") < text.index("] b ")


def test_add_session_errors(board: TodoBoard) -> None:
    board.add("a", "Do it")
    with pytest.raises(StoreError) as missing:
        board.add_session("zzz", "S-1")
    assert missing.value.code == "todo_not_found"
    with pytest.raises(StoreError) as bad:
        board.add_session("a", "not ok")
    assert bad.value.code == "bad_todo"
    board.move("a", "done")
    with pytest.raises(StoreError) as done:
        board.add_session("a", "S-1")
    assert done.value.code == "todo_done"


def test_add_returns_sha_and_titles_lists_every_section(board: TodoBoard) -> None:
    res = board.add("a", "Do it")
    assert res["sha"] == git(board.store.meta_dir, "rev-parse", "HEAD").strip()
    board.add("b", "Later")
    board.add("c", "Done thing")
    board.move("c", "done")

    assert board.titles() == ["Do it", "Later", "Done thing"]


def test_item_id_slug_suffixes_and_limits() -> None:
    free = lambda _: False  # noqa: E731
    assert item_id("Add pagination to GET /items (log:2026-12-20)", free) == (
        "add-pagination-to-get-items"
    )
    assert item_id("", free) == "note"
    taken = {"add-pagination-to-get-items"}
    assert item_id("Add pagination to GET /items", taken.__contains__) == (
        "add-pagination-to-get-items-2"
    )
    seen: list[str] = []

    def all_taken(candidate: str) -> bool:
        assert len(candidate) <= 40 and ID_RE.match(candidate)
        seen.append(candidate)
        return True

    with pytest.raises(StoreError) as err:
        item_id("x" * 50, all_taken)
    assert err.value.code == "todo_exists"
    assert len(seen) == 9


def test_old_lines_without_sessions_still_parse(board: TodoBoard) -> None:
    (board.store.memory_dir / "todo.md").write_text(
        "---\nname: todo\ntype: project\ndescription: d\nupdated: 2026-10-20\n---\n"
        "## Doing\n\n## Next\n- [P1] old Legacy line. See: a.md#X (log:2026-10-20)\n\n## Done\n",
        encoding="utf-8",
        newline="\n",
    )
    item = board.list()["next"][0]
    assert item["title"] == "Legacy line."
    assert item["see"] == "a.md#X"
    assert item["sessions"] == []
