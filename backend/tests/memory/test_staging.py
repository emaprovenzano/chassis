"""Staging queue: CRUD, CHECK constraints, add-time filters and the MCP tools over stdio."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from chassis.memory.repository import MemoryStore, StoreError
from chassis.memory.staging import StagingQueue


@pytest.fixture
def queue(tmp_path: Path) -> StagingQueue:
    return StagingQueue(tmp_path / ".chassis" / "staging.sqlite")


def test_add_pending_list_mark(queue: StagingQueue) -> None:
    a = queue.add("one", source="api", session_id="S-1")
    b = queue.add("two", "update", "topics/x.md", source="mcp")
    assert [n["id"] for n in queue.pending()] == [a, b]
    assert queue.pending()[0]["session_id"] == "S-1"
    queue.mark(a, "flushed", commit_sha="abc")
    assert [n["id"] for n in queue.pending()] == [b]
    done = queue.list(status="flushed")
    assert done[0]["commit_sha"] == "abc" and done[0]["flushed_at"]
    assert [n["id"] for n in queue.list()] == [b, a]
    assert [n["id"] for n in queue.list(before_id=b)] == [a]
    assert len(queue.list(limit=1)) == 1
    queue.mark(b, "rejected", reason="dup")
    assert queue.list(status="rejected")[0]["reason"] == "dup"
    with pytest.raises(StoreError):
        queue.mark(999, "flushed")


def test_wal_schema_and_checks(queue: StagingQueue) -> None:
    queue.add("x", source="api")
    conn = sqlite3.connect(queue.db_path)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO notes (created_at, source, kind, text) VALUES ('t','s','bad','x')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO notes (created_at, source, kind, text, status)"
            " VALUES ('t','s','remember','x','weird')"
        )
    conn.close()


@pytest.mark.parametrize(
    ("text", "kind", "code"),
    [
        ("token ghp_abcdefgh", "remember", "rejected:secret"),
        ("sk-abcdefghij", "remember", "rejected:secret"),
        ("Ricordati che la chiave è sk-FINTA123dfasdfas", "remember", "rejected:secret"),
        ("password=hunter2hunter2", "remember", "rejected:secret"),
        ("api_key: abcd1234efgh5678", "remember", "rejected:secret"),
        ("Token = 'a1b2c3d4e5f6'", "remember", "rejected:secret"),
        ("send Bearer abcdefghijklmnop1234", "remember", "rejected:secret"),
        ("x" * 2001, "remember", "too_long"),
        ("", "forget", "bad_text"),
        ("fine", "nope", "bad_kind"),
    ],
)
def test_add_rejections_store_nothing(queue: StagingQueue, text: str, kind: str, code: str) -> None:
    with pytest.raises(StoreError) as err:
        queue.add(text, kind, source="api")
    assert err.value.code == code
    assert queue.list() == []


@pytest.mark.parametrize(
    "text",
    [
        "Each server start generates a new token; open the printed URL",
        "token: generated at each start",
        "password policy: use a manager",
        "the api key lives in ~/.keys",
        "auth: required",
    ],
)
def test_prose_about_secrets_is_accepted(queue: StagingQueue, text: str) -> None:
    assert queue.add(text, source="api") > 0


def test_secret_in_target_rejected_and_queue_untouched(queue: StagingQueue) -> None:
    queue.add("fine", source="api")
    with pytest.raises(StoreError) as err:
        queue.add("fine too", target="topics/ghp_abcdefgh.md", source="api")
    assert err.value.code == "rejected:secret"
    assert [n["text"] for n in queue.pending()] == ["fine"]


def test_add_does_not_dedupe_pending(queue: StagingQueue) -> None:
    # Duplicate detection is the flush worker's job (it rejects with reason "duplicate"),
    # not the queue's: two identical notes are both queued.
    first = queue.add("23/10 dentist", source="mcp")
    second = queue.add("23/10 dentist", source="mcp")
    assert first != second
    assert [n["id"] for n in queue.pending()] == [first, second]


def test_frontmatter_secret_rejected(tmp_path: Path) -> None:
    meta = tmp_path / "p-notes"
    (meta / "memory" / "topics").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-staging-1"\n', encoding="utf-8", newline="\n"
    )
    legacy = meta / "memory" / "topics" / "old.md"
    legacy.write_text(
        "---\nname: ghp_legacytoken\ndescription: d\n---\n- a [stated]\n",
        encoding="utf-8",
        newline="\n",
    )
    store = MemoryStore(meta)
    with pytest.raises(StoreError) as err:
        store.write("topics/new.md", "---\nname: ghp_abcdefgh\ndescription: d\n---\n- a [stated]\n")
    assert err.value.code == "rejected:secret"
    with pytest.raises(StoreError) as err:
        store.write("topics/new.md", "---\nname: n\ndescription: AKIAABCDEFGH\n---\n- a [stated]\n")
    assert err.value.code == "rejected:secret"
    assert not (meta / "memory" / "topics" / "new.md").exists()

    # legacy file: the untouched frontmatter line stays editable
    version = store.read("topics/old.md")["version"]
    store.append("topics/old.md", "b [stated]", version)
    version = store.read("topics/old.md")["version"]
    with pytest.raises(StoreError) as err:
        store.str_replace("topics/old.md", "description: d", "description: sk_abcdefgh", version)
    assert err.value.code == "rejected:secret"


def test_mem_note_and_pending_over_stdio(tmp_path: Path) -> None:
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    db = tmp_path / ".chassis" / "staging.sqlite"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "chassis.cli", "mem", "mcp", "--meta-dir", str(meta), "--staging", str(db)],
    )

    async def scenario() -> None:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            res = await session.call_tool("mem_note", {"text": "likes tea"})
            assert not res.is_error
            note_id = json.loads(res.content[0].text)["id"]

            res = await session.call_tool("mem_note", {"text": "ghp_abcdefgh"})
            assert res.is_error
            assert json.loads(res.content[0].text)["error"] == "rejected:secret"

            res = await session.call_tool("mem_pending", {})
            pending = json.loads(res.content[0].text)
            assert [(n["id"], n["text"], n["kind"]) for n in pending] == [
                (note_id, "likes tea", "remember")
            ]
            assert set(pending[0]) == {"id", "kind", "text", "target", "created_at"}

    anyio.run(scenario)
    stored = StagingQueue(db).list()
    assert len(stored) == 1
    assert stored[0]["source"] == "mcp" and stored[0]["session_id"] is None
