"""The MEMORY.md rows follow the files."""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path

import pytest

from chassis.init import init_project
from chassis.init import plan as init_plan
from chassis.memory import index
from chassis.memory.repository import MemoryStore

INDEX = """# Memory index

Read a file only when its description is relevant.

| Path | Description | Updated |
|---|---|---|
| [[todo]] `todo.md` | Open work | 2026-01-01 |
| [[gone]] `topics/gone.md` | A file deleted by hand | 2026-01-01 |
| [[outside]] `../knowledge/x.md` | Not a memory file | 2026-01-01 |

## Where things stand
- text after the table stays
"""
TODAY = date.today().isoformat()
NEW = "---\nname: pricing\ndescription: How prices are set\n---\n- Prices are net [stated]\n"


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "x-notes"
    (meta / "memory" / "topics").mkdir(parents=True)
    (meta / "context").mkdir()
    (meta / "memory" / "MEMORY.md").write_text(INDEX, encoding="utf-8", newline="\n")
    (meta / "memory" / "todo.md").write_text(
        "---\nname: todo\ndescription: Open work\nupdated: 2026-01-01\n---\n## Doing\n",
        encoding="utf-8",
        newline="\n",
    )
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-index01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return meta


def index_text(meta: Path) -> str:
    return (meta / "memory" / "MEMORY.md").read_text(encoding="utf-8")


def test_a_new_file_gets_a_row_in_the_same_commit(meta: Path) -> None:
    MemoryStore(meta).write("topics/pricing.md", NEW)
    text = index_text(meta)
    assert f"| [[pricing]] `topics/pricing.md` | How prices are set | {TODAY} |" in text
    assert git(meta, "show", "--name-only", "--format=%s", "HEAD").split() == [
        "memory:",
        "write",
        "topics/pricing.md",
        "memory/MEMORY.md",
        "memory/topics/pricing.md",
    ]
    assert git(meta, "status", "--porcelain") == ""


def test_a_context_file_gets_a_row_with_its_context_path(meta: Path) -> None:
    store = MemoryStore(meta)
    store.write(
        "context/architecture.md", "---\nname: architecture\ndescription: Parts\n---\n## A\n"
    )
    assert f"`context/architecture.md` | Parts | {TODAY} |" in index_text(meta)


def test_a_write_bumps_the_date_and_keeps_the_description(meta: Path) -> None:
    store = MemoryStore(meta)
    store.write("todo.md", store_read(store, "todo.md") + "- more [stated]\n", version(store))
    assert f"| [[todo]] `todo.md` | Open work | {TODAY} |" in index_text(meta)


def test_a_row_of_a_missing_file_is_dropped_and_the_rest_stays(meta: Path) -> None:
    MemoryStore(meta).write("topics/pricing.md", NEW)
    text = index_text(meta)
    assert "topics/gone.md" not in text
    assert "../knowledge/x.md" in text  # a path outside the memory is not ours
    assert "## Where things stand\n- text after the table stays" in text


def test_the_index_itself_and_an_index_without_a_table_are_left_alone(meta: Path) -> None:
    store = MemoryStore(meta)
    store.write("MEMORY.md", "# Mine\n\nno table\n", version(store, "MEMORY.md"))
    store.write("topics/pricing.md", NEW)
    assert index_text(meta) == "# Mine\n\nno table\n"


def test_a_meta_without_an_index_gets_none(meta: Path) -> None:
    (meta / "memory" / "MEMORY.md").unlink()
    git(meta, "commit", "-qam", "no index")
    MemoryStore(meta).write("topics/pricing.md", NEW)
    assert not (meta / "memory" / "MEMORY.md").exists()


def test_add_rows_is_idempotent_and_escapes_the_cell_separator() -> None:
    once = index.add_rows(INDEX, [("topics/a.md", "a | b", "2026-02-02")])
    assert "| [[a]] `topics/a.md` | a / b | 2026-02-02 |" in once
    assert index.add_rows(once, [("topics/a.md", "other", "2026-03-03")]) == once


def store_read(store: MemoryStore, path: str) -> str:
    return (store.memory_dir / path).read_text(encoding="utf-8")


def version(store: MemoryStore, path: str = "todo.md") -> str:
    return store.read(path)["version"]


def test_init_adds_the_missing_context_rows_to_an_existing_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    root = tmp_path / "shop"
    meta = root / ".chassis"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "MEMORY.md").write_text(INDEX, encoding="utf-8", newline="\n")
    git(meta, "init", "-q")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    subprocess.run(["git", "init", "-q", str(root)], check=True)

    plan = init_project(root)
    text = index_text(meta)
    for name in ("architecture", "data-schema", "design-system", "product-rules", "roadmap"):
        assert f"`context/{name}.md`" in text
    assert any("index rows" in s.note for s in plan.changes)
    assert "chassis: index the context files" in git(meta, "log", "--format=%s")
    assert init_project(root).changes == []
