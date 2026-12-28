"""Every memory commit says who made it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.memory import history as history_mod
from chassis.memory.repository import MemoryStore, StoreError
from chassis.memory.service import UI_TRAILERS
from chassis.tools.registry import HARNESS_ENV, Tools, memory_context, provenance

PROFILE = "- Works on Linux [stated]\n"


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "x-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-prov01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return meta


def last_body(meta: Path) -> str:
    return git(meta, "log", "-1", "--format=%b")


def append(store: MemoryStore, meta: Path, line: str = "- More [stated]") -> None:
    version = store.read("profile.md")["version"]
    store.append("profile.md", line, version)


def test_session_commit_has_session_kind_and_provider(meta: Path) -> None:
    ctx = memory_context(meta, meta / "staging.sqlite", None, None, "run-1", "reasoning", "conn-a")
    version = ctx.store.read("profile.md")["version"]  # type: ignore[union-attr]
    ctx.store.apply("append", "profile.md", {"line": "- More [stated]"}, version)  # type: ignore[union-attr]

    body = last_body(meta)
    assert "Chassis-Session: run-1" in body
    assert "Chassis-Kind: reasoning" in body
    assert "Chassis-Provider: conn-a" in body
    assert git(meta, "log", "-1", "--format=%s").strip() == "memory: append profile.md"


def test_ui_commit_says_ui(meta: Path) -> None:
    append(MemoryStore(meta, trailers=UI_TRAILERS), meta)
    assert "Chassis-Source: ui" in last_body(meta)


def test_stdio_server_names_the_harness(meta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HARNESS_ENV, "opencode")
    assert provenance(None, None, None) == {"Chassis-Source": "external/opencode"}
    monkeypatch.delenv(HARNESS_ENV)
    assert provenance(None, None, None) == {"Chassis-Source": "external/unknown"}
    monkeypatch.setenv(HARNESS_ENV, "claude-code")
    ctx = memory_context(meta, meta / "staging.sqlite")
    version = ctx.store.read("profile.md")["version"]  # type: ignore[union-attr]
    ctx.store.apply("append", "profile.md", {"line": "- x [stated]"}, version)  # type: ignore[union-attr]
    assert "Chassis-Source: external/claude-code" in last_body(meta)


def session_ctx(meta: Path, kind: str = "reasoning"):  # noqa: ANN201
    return memory_context(meta, meta / "staging.sqlite", None, None, "run-1", kind, "conn-a")


def test_a_session_note_is_applied_at_once(meta: Path) -> None:
    """mem_note no longer only queues; the note is a normal memory write."""
    ctx = session_ctx(meta)

    out = Tools(ctx).mem_note("Likes green tea [stated]", target="profile.md")

    assert out["status"] == "applied"
    assert "- Likes green tea [stated]" in (meta / "memory" / "profile.md").read_text(
        encoding="utf-8"
    )
    body = last_body(meta)
    assert "Chassis-Kind: note" in body
    assert "Chassis-Origin: note/run-1" in body
    assert "Chassis-Session: run-1" in body
    stored = ctx.staging.get(out["id"])  # type: ignore[union-attr]
    assert stored is not None and stored["status"] == "flushed" and stored["reason"] == "auto"


def test_a_note_with_no_target_lands_in_the_inbox(meta: Path) -> None:
    ctx = session_ctx(meta, "worker")

    out = Tools(ctx).mem_note("A fact with no file [stated]")

    assert out["status"] == "applied"
    inbox = (meta / "memory" / "_inbox" / "extraction.md").read_text(encoding="utf-8")
    assert "- A fact with no file [stated]" in inbox


def test_a_note_already_in_the_file_is_a_duplicate(meta: Path) -> None:
    ctx = session_ctx(meta)
    assert (
        Tools(ctx).mem_note("Likes green tea [stated]", target="profile.md")["status"] == "applied"
    )

    again = Tools(ctx).mem_note("likes green tea", target="profile.md")

    assert again["status"] == "duplicate"


def test_a_context_note_is_applied_and_a_forget_with_no_match_is_rejected(meta: Path) -> None:
    (meta / "context").mkdir()
    (meta / "context" / "a.md").write_text(
        "---\nname: a\ntype: reference\ndescription: a\nupdated: 2026-11-01\n---\n",
        encoding="utf-8",
        newline="\n",
    )
    ctx = session_ctx(meta)

    forget = Tools(ctx).mem_note("drop it", kind="forget", target="profile.md")
    context = Tools(ctx).mem_note("Architecture changed [stated]", target="context/a.md")

    assert context["status"] == "applied"
    assert "- Architecture changed [stated]" in (meta / "context" / "a.md").read_text(
        encoding="utf-8"
    )
    stored = ctx.staging.get(forget["id"])  # type: ignore[union-attr]
    assert stored is not None and (stored["status"], stored["reason"]) == (
        "rejected",
        "no_match",
    )
    assert ctx.staging.pending() == []  # type: ignore[union-attr]


def test_mem_note_returns_the_store_refusal_and_keeps_the_note_pending(meta: Path) -> None:
    (meta / "context").mkdir()
    (meta / "context/a.md").write_text(
        "---\nname: a\ntype: reference\ndescription: a\nupdated: 2026-11-01\n---\n"
        "- api_key: Sup3rSecretValue99\n",
        encoding="utf-8",
        newline="\n",
    )
    ctx = session_ctx(meta)

    out = Tools(ctx).mem_note("A refused fact [stated]", target="context/a.md")

    assert out["status"] == "queued" and out["error"] == "rejected:secret"
    stored = ctx.staging.get(out["id"])  # type: ignore[union-attr]
    assert stored is not None and stored["status"] == "pending"


def test_todo_add_without_an_id_builds_it_from_the_text(meta: Path) -> None:
    ctx = session_ctx(meta)
    tools = Tools(ctx)

    first = tools.todo_add("Add pagination to GET /items")
    second = tools.todo_add("Add pagination to GET /items")
    explicit = tools.todo_add("With an explicit id", id="chosen")

    assert first["id"] == "add-pagination-to-get-items"
    assert second["id"] == "add-pagination-to-get-items-2"
    assert explicit["id"] == "chosen"
    text = (meta / "memory" / "todo.md").read_text(encoding="utf-8")
    assert "- [P2] add-pagination-to-get-items Add pagination to GET /items (log:" in text
    assert "- [P2] add-pagination-to-get-items-2 Add pagination to GET /items (log:" in text
    assert "- [P2] chosen With an explicit id (log:" in text


def test_mem_append_without_a_version_appends_and_a_stale_one_conflicts(meta: Path) -> None:
    ctx = session_ctx(meta)

    out = Tools(ctx).mem_append("profile.md", "- Another fact [stated]")

    assert out["committed"] is True
    assert out["sha"] == git(meta, "rev-parse", "HEAD").strip()
    assert "- Another fact [stated]" in (meta / "memory" / "profile.md").read_text(encoding="utf-8")
    with pytest.raises(StoreError) as err:
        Tools(ctx).mem_append("profile.md", "- Third fact [stated]", version="stale")
    assert err.value.code == "conflict"


def test_undo_removes_a_note_applied_at_once(meta: Path) -> None:
    ctx = session_ctx(meta)
    out = Tools(ctx).mem_note("Undo me [stated]", target="profile.md")
    sha = git(meta, "rev-parse", "HEAD").strip()

    result = history_mod.undo(
        meta,
        sha,
        ctx.staging.db_path.parent / history_mod.LOCK_FILE,  # type: ignore[union-attr]
    )
    ctx.staging.mark_undone(result["reverted"])  # type: ignore[union-attr]

    stored = ctx.staging.get(out["id"])  # type: ignore[union-attr]
    assert stored is not None and stored["reason"] == "auto-undone"
    assert "Undo me" not in (meta / "memory" / "profile.md").read_text(encoding="utf-8")


def test_history_shows_the_source(meta: Path) -> None:
    append(MemoryStore(meta, trailers=UI_TRAILERS), meta)
    ctx = memory_context(meta, meta / "staging.sqlite", None, None, "run-2", "worker", "c")
    version = ctx.store.read("profile.md")["version"]  # type: ignore[union-attr]
    ctx.store.apply("append", "profile.md", {"line": "- y [stated]"}, version)  # type: ignore[union-attr]

    rows = history_mod.history(meta, 10, {})
    assert rows[0]["source"] == "session" and rows[0]["session"] == "run-2"
    assert rows[0]["kind"] == "worker" and rows[0]["provider"] == "c"
    assert rows[1]["source"] == "ui" and rows[1]["session"] is None
    assert rows[2]["source"] is None  # the seed commit has no trailers
