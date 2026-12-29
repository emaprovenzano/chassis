"""Specs on disk: what the checkpoint gate reads (A-042, 15g: the agent writes them)."""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path

import pytest

from chassis import cli
from chassis.init import init_project
from chassis.init import plan as init_plan
from chassis.memory.repository import StoreError
from chassis.memory.specs import SpecError, archive, list_specs, next_number, parse_spec
from chassis.tools.registry import REASONING, WORKER, memory_context, tools_for

SPEC = """# A-040 — demo
- Repos: demo-api, demo-web
- Branch: feature/A-040-demo
"""


def test_parse_reads_branch_and_repos(tmp_path: Path) -> None:
    path = tmp_path / "A-040.md"
    path.write_text(SPEC, encoding="utf-8", newline="\n")
    info = parse_spec(path)
    assert info.branch == "feature/A-040-demo"
    assert info.repos == ("demo-api", "demo-web")
    assert info.title == "demo"  # the "A-040 — " prefix is dropped


def test_parse_accepts_the_old_repo_line(tmp_path: Path) -> None:
    path = tmp_path / "A-041.md"
    path.write_text(
        "# A-041 — x\n- Repo: demo-api\n- Branch: fix/A-041-x\n", encoding="utf-8", newline="\n"
    )
    assert parse_spec(path).repos == ("demo-api",)


def test_parse_wants_both_lines(tmp_path: Path) -> None:
    path = tmp_path / "A-042.md"
    path.write_text("# A-042\n- Branch: feature/A-042-x\n", encoding="utf-8", newline="\n")
    with pytest.raises(SpecError, match="Repos"):
        parse_spec(path)
    path.write_text("# A-042\n- Repos: demo-api\n", encoding="utf-8", newline="\n")
    with pytest.raises(SpecError, match="Branch"):
        parse_spec(path)


def test_parse_rejects_a_repo_name_that_is_not_a_directory_name(tmp_path: Path) -> None:
    path = tmp_path / "A-043.md"
    path.write_text(
        "# A-043\n- Repos: ../etc\n- Branch: feature/A-043-x\n", encoding="utf-8", newline="\n"
    )
    with pytest.raises(SpecError, match="invalid repo name"):
        parse_spec(path)


def meta_with_specs(tmp_path: Path) -> Path:
    meta = tmp_path / "meta"
    (meta / "specs").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "specs"\n\n[project]\nid = "test-specs-0001"\n', encoding="utf-8", newline="\n"
    )
    (meta / "specs" / "A-050-thing.md").write_text("# A-050 — The thing\n", encoding="utf-8")
    (meta / "specs" / "A-050-notes.md").write_text("notes\n", encoding="utf-8")
    (meta / "specs" / "A-0500.md").write_text("# A-0500 — other\n", encoding="utf-8")
    (meta / "specs" / "A-051.md").write_text("# A-051 — open one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "init"], check=True)
    return meta


def commit_count(meta: Path) -> int:
    out = subprocess.run(
        ["git", "-C", str(meta), "rev-list", "--count", "HEAD"], capture_output=True, text=True
    )
    return int(out.stdout)


def test_archive_moves_spec_and_notes_indexes_and_commits_once(tmp_path: Path) -> None:
    meta = meta_with_specs(tmp_path)
    today = date.today()
    month = today.strftime("%Y-%m")

    result = archive(meta, "A-050")

    folder = meta / "specs" / "archive" / month
    assert sorted(p.name for p in folder.iterdir()) == ["A-050-notes.md", "A-050-thing.md"]
    assert sorted(p.name for p in (meta / "specs").glob("*.md")) == ["A-0500.md", "A-051.md"]
    index = (meta / "specs" / "archive" / "INDEX.md").read_text(encoding="utf-8")
    assert index == f"A-050 — The thing — {today.isoformat()}\n"
    assert commit_count(meta) == 2 and result["committed"] is True
    status = subprocess.run(
        ["git", "-C", str(meta), "status", "--porcelain"], capture_output=True, text=True
    )
    assert status.stdout == ""
    archive(meta, "A-051")
    index = (meta / "specs" / "archive" / "INDEX.md").read_text(encoding="utf-8")
    assert index.splitlines()[1].startswith("A-051 — open one — ")


def test_archive_refuses_a_bad_or_missing_id(tmp_path: Path) -> None:
    meta = meta_with_specs(tmp_path)
    for bad in ("A-999", "../x", "A-05", "A-050.md"):
        with pytest.raises(SpecError):
            archive(meta, bad)
    assert commit_count(meta) == 1


def test_the_next_free_number_counts_the_archive(tmp_path: Path) -> None:
    meta = meta_with_specs(tmp_path)
    # A-088-007: new specs are S-NNNNN; other ids are not counted and not renamed.
    assert next_number(meta) == "S-00001"
    (meta / "specs" / "S-00003.md").write_text("# S-00003 — new\n", encoding="utf-8")
    assert next_number(meta) == "S-00004"
    archive(meta, "S-00003")
    assert next_number(meta) == "S-00004"
    assert archive(meta, "A-050")["next_free"] == "S-00004"


def test_the_next_free_number_on_an_empty_folder_is_s_00001(tmp_path: Path) -> None:
    meta = tmp_path / "empty"
    (meta / "specs").mkdir(parents=True)

    assert next_number(meta) == "S-00001"


def test_the_tool_is_for_reasoning_sessions_only(tmp_path: Path) -> None:
    meta = meta_with_specs(tmp_path)
    reasoning = memory_context(meta, tmp_path / "staging.sqlite", kind=REASONING)
    worker = memory_context(meta, tmp_path / "staging.sqlite", kind=WORKER)
    assert "spec_archive" in tools_for(reasoning)
    assert "spec_archive" not in tools_for(worker)

    from chassis.tools.registry import Tools

    answer = Tools(reasoning).spec_archive("A-050")
    assert answer["files"] == ["A-050-notes.md", "A-050-thing.md"]
    assert answer["worktrees"] == []
    with pytest.raises(StoreError) as missing:
        Tools(reasoning).spec_archive("A-050")
    assert missing.value.code == "spec_archive"


def test_cli_spec_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    root = tmp_path / "shop"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    init_project(root)
    specs = root / ".chassis" / "specs"
    specs.mkdir()
    (specs / "A-001.md").write_text("# A-001 — first\n", encoding="utf-8")

    assert cli.main(["spec", "archive", "A-001", "--root", str(root)]) == 0
    assert not (specs / "A-001.md").exists()
    assert list((specs / "archive").glob("*/A-001.md"))
    assert cli.main(["spec", "archive", "A-001", "--root", str(root)]) == 1


def test_a_specs_index_through_a_link_outside_is_not_listed(tmp_path: Path) -> None:
    meta = tmp_path / "meta"
    (meta / "specs").mkdir(parents=True)
    outside = tmp_path / "outside-index.md"
    outside.write_text(
        "| Spec | Title | Status |\n|---|---|---|\n| A-001 | x | done |\n", encoding="utf-8"
    )
    (meta / "specs" / "INDEX.md").symlink_to(outside)

    assert list_specs(meta) == []
