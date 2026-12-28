"""``scan``: every kind of source is found, the excluded ones are listed with a reason, no model."""

from __future__ import annotations

import subprocess
from pathlib import Path

from gather_helpers import acme, heap, init_meta, make_service, native_memory, repo_only, write

from chassis.gather.scan import scan


def by_label(sources):  # noqa: ANN001, ANN201
    return {s.label: s for s in sources}


init = init_meta


def test_acme_style_meta(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    found = by_label(scan(root, init(root), tmp_path / "claude"))
    wanted = "workspace/acme-notes:"
    assert found[wanted + "old-context/overview.md"].guess == "identity"
    assert found[wanted + "old-context/architecture.md"].guess == "architecture"
    assert found[wanted + "old-context/ui-ux.md"].guess == "design-system"
    assert found[wanted + "ops/deploy.md"].guess == "ops"
    archived = found[wanted + "context-history/2026-01.md"]
    assert (archived.guess, archived.routed) == ("history", True)
    copy = found[wanted + "root-dir/CLAUDE.md"]
    assert (copy.guess, copy.routed) == ("skip", True)
    assert found[wanted + "ops/chassis.toml"].skipped == "chassis or git configuration"


def test_chassis_meta_style_heap(tmp_path: Path) -> None:
    root = heap(tmp_path / "ws")
    found = by_label(scan(root, init(root), tmp_path / "claude"))
    wanted = "workspace/demo-notes:"
    mock = found[wanted + "design/mock.png"]
    assert (mock.guess, mock.routed, mock.skipped) == ("mockup", True, "")
    assert found[wanted + "knowledge/ui-visual/index.html"].guess == "mockup"
    assert found[wanted + "notes/old.bak/a.md"].skipped == "backup copy"
    assert found[wanted + "design/huge.png"].skipped.startswith("mockup over")
    assert found[wanted + "memory/data.bin"].skipped == "not text"
    assert found[wanted + "reviews/review-1.md"].guess == "history"
    assert found[wanted + "specs/S-00001.md"].guess == "spec"
    assert found[wanted + "memory/decisions.md"].skipped == ""
    assert found[wanted + "knowledge/architecture.md"].guess == "architecture"


def test_repo_with_only_agent_files(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    write(root / "opencode.json", '{"instructions": ["docs/extra.md", "https://x.test/a.md"]}')
    write(root / "docs" / "extra.md", "# Extra\n")
    write(root / ".windsurfrules", "be brief\n")
    write(root / ".cursorrules", "be terse\n")
    write(root / "AGENTS.md", "# Solo agents\nDifferent from CLAUDE.\n")
    write(tmp_path / "ws" / "GEMINI.md", "# workspace file\n")
    found = by_label(scan(root, init(root), tmp_path / "claude"))
    assert {"root:CLAUDE.md", "root:AGENTS.md", "root:.windsurfrules"} <= set(found)
    assert found["root:.cursor/rules/style.mdc"].guess == "agent-rules"
    assert found["root:.cursorrules"].guess == "agent-rules"
    assert "workspace:GEMINI.md" in found
    assert found["docs:extra.md"].kind == "docs"
    assert "root:docs/extra.md" in found  # named by opencode.json


def test_a_workspace_import_is_a_source_and_a_meta_sibling_is_not(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    root = ws / "api"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (ws / "web").mkdir()
    write(ws / "notes" / "extra.md", "# Imported notes\n")
    write(ws / "x-notes" / "chassis.toml", 'name = "x"\n')
    write(root / "CLAUDE.md", "@../notes\n")
    found = by_label(scan(root, init(root), tmp_path / "claude"))

    assert "workspace/notes:extra.md" in found
    assert not any("x-notes" in label for label in found)


def test_chassis_generated_block_is_not_a_source(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    meta = init(root)  # init adds its block to AGENTS.md and CLAUDE.md
    found = by_label(scan(root, meta, tmp_path / "claude"))
    assert found["root:CLAUDE.md"].skipped == ""  # the user's own text stays
    write(root / "GEMINI.md", "<!-- chassis:begin -->\nblock\n<!-- chassis:end -->\n")
    again = by_label(scan(root, meta, tmp_path / "claude"))
    assert again["root:GEMINI.md"].skipped.startswith("empty")


def test_native_claude_memory_of_the_project_and_the_workspace(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    claude = tmp_path / "claude"
    native_memory(claude, root)
    native_memory(claude, root.parent, "ws_notes.md")
    found = by_label(scan(root, init(root), claude))
    assert found["claude-memory:user_notes.md"].kind == "native-memory"
    assert "claude-memory-workspace:ws_notes.md" in found


def test_excluded_files_have_a_reason(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    write(root / "docs" / "big.md", "x" * 250_000)
    write(root / "docs" / "node_modules" / "pkg" / "readme.md", "# lib\n")
    write(root / "docs" / "copy.md", "# Solo\nUse tabs.\n")  # same bytes as CLAUDE.md
    write(root / "docs" / "empty.md", "\n")
    found = by_label(scan(root, init(root), tmp_path / "claude"))
    assert found["docs:big.md"].skipped.startswith("over")
    assert found["root:CLAUDE.md"].skipped == "same content as docs:copy.md"  # label order
    assert found["docs:empty.md"].skipped.startswith("empty")
    assert not any("node_modules" in label for label in found)


def test_the_target_meta_and_its_generated_files_are_never_sources(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    meta = init(root)
    labels = set(by_label(scan(root, meta, tmp_path / "claude")))
    assert not any(".chassis" in label or "memory/" in label for label in labels)


def test_scan_makes_no_model_call(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    init(root)
    service, seen, _, _ = make_service(root, tmp_path, model=False)
    assert service.scan()
    assert seen == []


def test_workspace_that_is_not_a_repo_gives_its_sibling_metas_and_imports(tmp_path: Path) -> None:
    ws = tmp_path / "acme-workspace"
    root = ws / "acme-be"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (ws / "acme-fe").mkdir()
    meta = ws / "acme-notes"
    write(meta / "old-context" / "overview.md", "# Overview\n")
    write(meta / "ops" / "deploy.md", "# Deploy\n")
    write(meta / "root-dir" / "CLAUDE.md", "# copy\n")
    write(meta / "context-history" / "old.md", "# old\n")
    write(ws / "notes" / "extra.md", "# imported file\n")
    write(ws / "CLAUDE.md", "@acme-notes\nsee @notes/extra.md.\n")
    write(meta / "CLAUDE.md", "# meta claude\n")
    found = by_label(scan(root, init(root), tmp_path / "claude"))
    wanted = "workspace/acme-notes:"
    assert found[wanted + "old-context/overview.md"].guess == "identity"
    assert found[wanted + "ops/deploy.md"].guess == "ops"
    assert found[wanted + "context-history/old.md"].routed is True
    assert wanted + "CLAUDE.md" in found
    assert "workspace:notes/extra.md" in found
    assert "workspace:CLAUDE.md" in found
    labels = list(found)
    assert not any(label.count("old-context") and "old-context:" in label for label in labels)
    assert not any(".chassis" in label for label in labels)  # never the project's own meta


def test_a_docs_folder_that_is_a_link_is_not_walked(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    outside = tmp_path / "elsewhere"
    write(outside / "a.md", "# Out there\n")
    (root / "docs").symlink_to(outside)

    labels = set(by_label(scan(root, init(root), tmp_path / "claude")))

    assert not any(label.startswith("docs:") for label in labels)


def test_a_real_docs_folder_is_still_walked(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    write(root / "docs" / "a.md", "# Here\n")

    labels = set(by_label(scan(root, init(root), tmp_path / "claude")))

    assert "docs:a.md" in labels
