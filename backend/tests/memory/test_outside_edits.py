"""A write outside the store is committed as external, Undo reverts it, secrets refused."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.memory import history as history_mod
from chassis.memory.errors import StoreError
from chassis.memory.repository import MemoryStore
from chassis.memory.service import external_view

PROFILE = "- Works on Linux [stated]\n"


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "x-notes"
    (meta / "memory" / "topics").mkdir(parents=True)
    (meta / "context").mkdir()
    (meta / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (meta / "outside.md").write_text("not memory\n", encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-out01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return meta


def test_a_plain_file_write_is_committed_as_external_and_undo_reverts_it(meta: Path) -> None:
    store = MemoryStore(meta)
    (meta / "memory" / "profile.md").write_text(PROFILE + "- Edited by hand\n", encoding="utf-8")
    (meta / "memory" / "topics" / "new.md").write_text("- A new file\n", encoding="utf-8")
    (meta / "outside.md").write_text("changed, but not memory\n", encoding="utf-8")

    held = store.capture_external()

    assert held.committed == ["memory/profile.md", "memory/topics/new.md"] and held.refused == []
    assert git(meta, "log", "-1", "--format=%s").strip() == (
        "memory: external edit profile.md, topics/new.md"
    )
    assert "Chassis-Source: external/files" in git(meta, "log", "-1", "--format=%b")
    assert git(meta, "status", "--porcelain").strip() == "M outside.md"  # not ours, left alone
    assert store.capture_external().committed == []  # nothing new: no second commit

    edit = history_mod.history(meta, 5, {})[0]
    assert edit["source"] == "external/files" and edit["undoable"]
    history_mod.undo(meta, edit["sha"], store.lock_path)
    assert (meta / "memory" / "profile.md").read_text(encoding="utf-8") == PROFILE
    assert not (meta / "memory" / "topics" / "new.md").exists()


def test_context_files_and_deletions_are_caught_too(meta: Path) -> None:
    store = MemoryStore(meta)
    (meta / "context" / "stack.md").write_text("# Stack\n", encoding="utf-8")
    (meta / "memory" / "profile.md").unlink()

    held = store.capture_external()

    assert sorted(held.committed) == ["context/stack.md", "memory/profile.md"]
    assert git(meta, "status", "--porcelain", "--", "memory", "context").strip() == ""


def test_a_store_write_commits_an_earlier_outside_edit_first(meta: Path) -> None:
    store = MemoryStore(meta)
    (meta / "memory" / "profile.md").write_text(PROFILE + "- By hand\n", encoding="utf-8")
    version = store.read("profile.md")["version"]

    store.append("profile.md", "- Through the store [stated]", version)

    subjects = git(meta, "log", "-2", "--format=%s").splitlines()
    assert subjects == ["memory: append profile.md", "memory: external edit profile.md"]


def test_a_secret_in_an_outside_edit_is_not_committed(meta: Path) -> None:
    store = MemoryStore(meta)
    (meta / "memory" / "profile.md").write_text(
        PROFILE + "- api_key: abcd12345678efgh\n", encoding="utf-8"
    )
    (meta / "memory" / "topics" / "ok.md").write_text("- fine\n", encoding="utf-8")

    held = store.capture_external()

    assert held.refused == ["memory/profile.md"] and held.committed == ["memory/topics/ok.md"]
    assert "profile.md" in git(meta, "status", "--porcelain")  # still on disk, uncommitted
    assert "abcd1234" not in git(meta, "log", "-p", "-3")
    shown = external_view(store)
    assert shown["refused"] == ["profile.md"]
    assert [e["files"] for e in shown["edits"]] == [["memory/topics/ok.md"]]

    version = store.read("profile.md")["version"]
    with pytest.raises(StoreError) as caught:
        store.append("profile.md", "- more [stated]", version)
    assert caught.value.code == "rejected:secret"


def test_an_undone_external_edit_leaves_the_notice(meta: Path) -> None:
    store = MemoryStore(meta)
    (meta / "memory" / "profile.md").write_text(PROFILE + "- By hand\n", encoding="utf-8")
    sha = external_view(store)["edits"][0]["sha"]

    history_mod.undo(meta, sha, store.lock_path)

    assert external_view(store)["edits"] == []


def test_the_listing_catches_edits_and_a_repo_without_git_is_fine(
    meta: Path, tmp_path: Path
) -> None:
    from chassis.memory.service import MemoryStack, listing

    stack = MemoryStack.create(meta, tmp_path / "staging.sqlite", None)
    (meta / "memory" / "profile.md").write_text(PROFILE + "- By hand\n", encoding="utf-8")
    listing(stack)
    assert git(meta, "log", "-1", "--format=%s").startswith("memory: external edit")

    plain = tmp_path / "plain-notes"
    (plain / "memory").mkdir(parents=True)
    (plain / "chassis.toml").write_text(
        'name = "plain"\n\n[project]\nid = "test-mem-plain1"\n', encoding="utf-8", newline="\n"
    )
    (plain / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8")
    assert MemoryStore(plain).capture_external().committed == []
