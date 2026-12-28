"""What an extraction applies at once, in one commit, and what waits."""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path

import pytest

from chassis.memory import history, review
from chassis.memory.service import MemoryStack
from chassis.memory.todo import TodoBoard

TAG = "(log:2026-11-16)"
INDEX = (
    "---\nname: index\ntype: reference\ndescription: the index\nupdated: 2026-11-01\n---\n"
    "| file | description | updated |\n|---|---|---|\n"
    "| [[ops]] `topics/ops.md` | how to run it | 2026-11-01 |\n"
)
OPS = (
    "---\nname: ops\ntype: reference\ndescription: how to run it\nupdated: 2026-11-01\n---\n"
    "- a [stated]\n"
)
CONTEXT = "---\nname: arch\ntype: reference\ndescription: arch\nupdated: 2026-11-01\n---\n"


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def stack(tmp_path: Path) -> MemoryStack:
    meta = tmp_path / "proj-notes"
    (meta / "memory/topics").mkdir(parents=True)
    (meta / "context").mkdir()
    git(meta, "init", "-q", "-b", "main")
    git(meta, "config", "user.name", "t")
    git(meta, "config", "user.email", "t@t")
    (meta / "memory/MEMORY.md").write_text(INDEX, encoding="utf-8", newline="\n")
    (meta / "memory/topics/ops.md").write_text(OPS, encoding="utf-8", newline="\n")
    (meta / "context/architecture.md").write_text(CONTEXT, encoding="utf-8", newline="\n")
    git(meta, "add", ".")
    git(meta, "commit", "-q", "-m", "init")
    return MemoryStack.create(meta, tmp_path / "state" / "staging.sqlite", None)


def note(stack: MemoryStack, text: str, target: str | None = None) -> int:
    kind = "update" if target else "remember"
    return stack.staging.add(text, kind, target, source="extraction/S-1", session_id="S-1")


def commits(stack: MemoryStack) -> int:
    return int(git(stack.meta_dir, "rev-list", "--count", "HEAD"))


def test_notes_are_applied_in_one_commit_including_context_and_missing_files(
    stack: MemoryStack,
) -> None:
    ids = [
        note(stack, f"Ops fact one {TAG}", "topics/ops.md"),
        note(stack, f"Ops fact two {TAG}", "topics/ops.md"),
        note(stack, f"A fact with no file {TAG}"),
        note(stack, f"Architecture changed {TAG}", "context/architecture.md"),
        note(stack, f"Names a file that is not there {TAG}", "topics/ghost.md"),
    ]
    before = commits(stack)

    result = review.apply_extraction(stack, "S-1", ids, "claude-pro")

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    assert commits(stack) == before + 1  # one commit for the session
    ops = (stack.memory_dir / "topics/ops.md").read_text(encoding="utf-8")
    assert f"- Ops fact one {TAG}" in ops and f"- Ops fact two {TAG}" in ops
    context = (stack.meta_dir / "context/architecture.md").read_text(encoding="utf-8")
    assert f"- Architecture changed {TAG}" in context
    inbox = (stack.memory_dir / review.INBOX).read_text(encoding="utf-8")
    assert f"- A fact with no file {TAG}" in inbox
    assert f"- Names a file that is not there {TAG}" in inbox
    body = git(stack.meta_dir, "log", "-1", "--format=%B")
    assert "Chassis-Session: S-1" in body and "Chassis-Origin: extraction/S-1" in body
    applied = [stack.staging.get(i) for i in ids]
    assert {n["status"] for n in applied} == {"flushed"}  # type: ignore[index]
    assert {n["reason"] for n in applied} == {"auto"}  # type: ignore[index]
    assert {n["commit_sha"] for n in applied} == {git(stack.meta_dir, "rev-parse", "HEAD")}  # type: ignore[index]
    assert stack.staging.pending() == []


def test_a_note_applied_as_a_note_says_so_in_its_commit(stack: MemoryStack) -> None:
    """A note a session writes carries kind and origin ``note``."""
    ids = [note(stack, f"A written note {TAG}", "topics/ops.md")]

    result = review.apply_extraction(stack, "S-1", ids, "claude-pro", kind="note")

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    body = git(stack.meta_dir, "log", "-1", "--format=%B")
    assert "Chassis-Kind: note" in body
    assert "Chassis-Origin: note/S-1" in body


def test_undo_reverts_the_commit_and_the_notes_do_not_return_to_the_queue(
    stack: MemoryStack,
) -> None:
    ids = [note(stack, f"Ops fact {TAG}", "topics/ops.md")]
    review.apply_extraction(stack, "S-1", ids)
    sha = git(stack.meta_dir, "rev-parse", "HEAD")

    result = history.undo(stack.meta_dir, sha, stack.lock_path)
    stack.staging.mark_undone(result["reverted"])

    found = stack.staging.get(ids[0])
    assert found is not None and found["reason"] == "auto-undone"
    assert not review.actionable(found)  # not re-opened as a pending note
    assert "Ops fact" not in (stack.memory_dir / "topics/ops.md").read_text(encoding="utf-8")


def test_a_note_the_store_refuses_stays_pending(stack: MemoryStack) -> None:
    with (stack.memory_dir / "topics/ops.md").open("a", encoding="utf-8") as handle:
        handle.write("- api_key: Sup3rSecretValue99\n")
    good = note(stack, f"A fact with no file {TAG}")
    secret = note(stack, f"Deploy fails {TAG}", "topics/ops.md")

    result = review.apply_extraction(stack, "S-1", [good, secret])

    assert result == {
        "applied": [good],
        "queued": [secret],
        "duplicates": [],
        "errors": {secret: "rejected:secret"},
    }
    assert stack.staging.get(secret)["status"] == "pending"  # type: ignore[index]


def test_a_note_already_in_its_file_or_written_by_the_session_is_dropped_as_a_duplicate(
    stack: MemoryStack,
) -> None:
    with (stack.memory_dir / "topics/ops.md").open("a", encoding="utf-8") as handle:
        handle.write("- Ops runs on port 9000 [stated]\n")
    again = note(stack, "OPS runs   on port 9000 (log:2026-11-16)", "topics/ops.md")  # case, spaces
    saved = note(stack, f"Port is 8765 {TAG}")
    fresh = note(stack, f"Something new {TAG}", "topics/ops.md")
    written = ("- Port is 8765 (log:2026-11-15)",)

    result = review.apply_extraction(stack, "S-1", [again, saved, fresh], written=written)

    assert result == {"applied": [fresh], "queued": [], "duplicates": [again, saved], "errors": {}}
    dropped = stack.staging.get(again)
    assert dropped is not None and (dropped["status"], dropped["reason"]) == (
        "rejected",
        "duplicate",
    )
    assert not (stack.memory_dir / review.INBOX).exists()  # nothing reached the inbox


def test_a_todo_note_is_applied(stack: MemoryStack) -> None:
    ids = [note(stack, f"The only todo is overdue {TAG}", "todo.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    text = (stack.memory_dir / "todo.md").read_text(encoding="utf-8")
    assert "## Next" in text
    assert f"- [P2] the-only-todo-is-overdue The only todo is overdue {TAG}" in text


def test_a_forget_note_removes_the_matching_line(stack: MemoryStack) -> None:
    ids = [
        stack.staging.add(
            "- a [stated]",
            "forget",
            "topics/ops.md",
            source="extraction/S-1",
            session_id="S-1",
        )
    ]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    ops = (stack.memory_dir / "topics/ops.md").read_text(encoding="utf-8")
    assert "- a [stated]" not in ops
    stored = stack.staging.get(ids[0])
    assert stored is not None
    assert (stored["status"], stored["reason"]) == ("flushed", "auto")
    assert stored["commit_sha"] == git(stack.meta_dir, "rev-parse", "HEAD")


def test_a_forget_note_that_matches_nothing_is_rejected(stack: MemoryStack) -> None:
    ids = [
        stack.staging.add(
            "nothing like this line",
            "forget",
            "topics/ops.md",
            source="extraction/S-1",
            session_id="S-1",
        )
    ]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": [], "queued": [], "duplicates": [], "errors": {}}
    stored = stack.staging.get(ids[0])
    assert stored is not None
    assert (stored["status"], stored["reason"]) == ("rejected", "no_match")
    assert stack.staging.pending() == []


def test_a_context_conventions_note_is_applied(stack: MemoryStack) -> None:
    conventions = stack.meta_dir / "context/conventions.md"
    conventions.write_text(CONTEXT, encoding="utf-8", newline="\n")
    ids = [note(stack, f"Name it plainly {TAG}", "context/conventions.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    assert f"- Name it plainly {TAG}" in conventions.read_text(encoding="utf-8")


def test_apply_extraction_routes_todo_inbox_and_existing_targets(stack: MemoryStack) -> None:
    stack.store.write("areas/a.md", "## S\n- base [stated]\n")
    ids = [
        note(stack, f"A todo {TAG}", "todo.md"),
        note(stack, f"Another todo {TAG}", "memory/todo.md"),
        note(stack, f"Index note {TAG}", "MEMORY.md"),
        note(stack, f"Area note {TAG}", "memory/areas/a.md"),
    ]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    todo = (stack.memory_dir / "todo.md").read_text(encoding="utf-8")
    assert "## Next" in todo
    next_sec = todo.split("## Next", 1)[1].split("## Done", 1)[0]
    assert f"- [P2] a-todo A todo {TAG}" in next_sec
    assert f"- [P2] another-todo Another todo {TAG}" in next_sec
    listed = [i["text"] for i in TodoBoard(stack.store, None).list()["next"]]
    assert listed == ["A todo", "Another todo"]
    inbox = (stack.memory_dir / review.INBOX).read_text(encoding="utf-8")
    assert f"- Index note {TAG}" in inbox
    index = (stack.memory_dir / "MEMORY.md").read_text(encoding="utf-8")
    assert "Index note" not in index and "`areas/a.md`" in index
    areas = (stack.memory_dir / "areas/a.md").read_text(encoding="utf-8")
    assert f"- Area note {TAG}" in areas
    expected = {
        ids[0]: "memory/todo.md",
        ids[1]: "memory/todo.md",
        ids[2]: "memory/_inbox/extraction.md",
        ids[3]: "memory/areas/a.md",
    }
    for nid, path in expected.items():
        stored = stack.staging.get(nid)
        assert stored is not None
        sha = stored["commit_sha"]
        assert sha and git(stack.meta_dir, "rev-parse", sha)
        changed = git(stack.meta_dir, "show", "--name-only", "--pretty=format:", sha).split()
        assert path in changed


def test_a_todo_note_equal_to_an_existing_item_is_a_duplicate(stack: MemoryStack) -> None:
    TodoBoard(stack.store, None).add("do-it", "Do it", priority=2)
    ids = [note(stack, "do it (log:2026-11-16)", "todo.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": [], "queued": [], "duplicates": ids, "errors": {}}
    assert stack.staging.get(ids[0])["status"] == "rejected"  # type: ignore[index]


def test_an_untagged_note_gets_todays_tag(stack: MemoryStack) -> None:
    stack.store.write("areas/a.md", "## S\n- base [stated]\n")
    ids = [note(stack, "A fresh fact", "areas/a.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result["applied"] == ids
    text = (stack.memory_dir / "areas/a.md").read_text(encoding="utf-8")
    assert f"- A fresh fact (log:{date.today().isoformat()})" in text


def test_duplicates_compare_whole_lines(stack: MemoryStack) -> None:
    version = stack.store.read("topics/ops.md")["version"]
    stack.store.write(
        "topics/ops.md",
        OPS.replace("- a [stated]\n", "- Use X and Y for search [stated]\n"),
        version,
    )
    first = note(stack, "Use X (log:2026-11-16)", "topics/ops.md")

    one = review.apply_extraction(stack, "S-1", [first])

    assert one == {"applied": [first], "queued": [], "duplicates": [], "errors": {}}
    again = note(stack, "use x", "topics/ops.md")

    two = review.apply_extraction(stack, "S-1", [again])

    assert two == {"applied": [], "queued": [], "duplicates": [again], "errors": {}}


def test_a_secret_in_an_existing_context_file_refuses_the_note(stack: MemoryStack) -> None:
    conventions = stack.meta_dir / "context/conventions.md"
    conventions.write_text(CONTEXT + "- api_key: Sup3rSecretValue99\n", encoding="utf-8")
    ids = [note(stack, f"Fine fact {TAG}", "context/conventions.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {
        "applied": [],
        "queued": ids,
        "duplicates": [],
        "errors": {ids[0]: "rejected:secret"},
    }
    assert stack.staging.get(ids[0])["status"] == "pending"  # type: ignore[index]


def test_a_dotted_memory_index_target_goes_to_the_inbox(stack: MemoryStack) -> None:
    ids = [note(stack, f"A note for the index {TAG}", "memory/./MEMORY.md")]

    result = review.apply_extraction(stack, "S-1", ids)

    assert result == {"applied": ids, "queued": [], "duplicates": [], "errors": {}}
    inbox = (stack.memory_dir / review.INBOX).read_text(encoding="utf-8")
    assert f"- A note for the index {TAG}" in inbox
    index = (stack.memory_dir / "MEMORY.md").read_text(encoding="utf-8")
    assert "A note for the index" not in index
