"""``apply``: copy, convert, merge by the plan; no target overwritten; sources untouched."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from gather_helpers import (
    acme,
    answer_for,
    conversion,
    hash_tree,
    heap,
    init_meta,
    make_service,
    write,
)

ROLES = {
    "overview": ("identity", None),
    "architecture": ("architecture", None),
    "ui-ux": ("design-system", None),
    "deploy": ("ops", None),
}


def git_log(meta: Path, *paths: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), "log", "--format=%s%n%b%n--", *("--", *paths)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def respond(prompt: str) -> str:
    if "Context sorter" in prompt:
        return answer_for(prompt, ROLES)
    if "Target: memory/project.md" in prompt:
        return conversion(
            "## Purpose\n- Acme tracks parcels. (log:2026-11-14)\n",
            "what Acme is",
        )
    return conversion("## Components\nA service and a worker.\n", "the architecture")


async def test_apply_writes_through_the_store_and_leaves_the_sources_alone(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, respond)
    sources = hash_tree(tmp_path / "ws" / "acme-notes", root)
    await service.plan()
    results = await service.apply()
    assert [r for r in results if r.status == "failed"] == []
    assert hash_tree(tmp_path / "ws" / "acme-notes", root) == sources  # nothing touched
    arch = (meta / "context" / "architecture.md").read_text(encoding="utf-8")
    assert "A service and a worker." in arch and arch.startswith("---\nname: architecture")
    assert "## Entities" not in arch  # the empty template was replaced by the body
    project = (meta / "memory" / "project.md").read_text(encoding="utf-8")
    assert "Acme tracks parcels." in project and "## Purpose" in project
    assert (meta / "ops" / "deploy.md").read_text(encoding="utf-8").startswith("# Deploy")
    assert (meta / "history" / "imported").is_dir()
    log = git_log(meta, "context/architecture.md")
    trailer = "Chassis-Source: context/root:CLAUDE.md, "
    assert trailer + "workspace/acme-notes:old-context/architecture.md" in log
    assert "workspace/acme-notes:ops/deploy.md" in git_log(meta, "ops/deploy.md")
    index = (meta / "memory" / "MEMORY.md").read_text(encoding="utf-8")
    assert "context/architecture.md" in index


async def test_one_commit_per_target(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, respond)
    await service.plan()
    before = subprocess.run(
        ["git", "-C", str(meta), "rev-list", "--count", "HEAD"], capture_output=True, text=True
    ).stdout
    await service.apply()
    after = subprocess.run(
        ["git", "-C", str(meta), "rev-list", "--count", "HEAD"], capture_output=True, text=True
    ).stdout
    # architecture.md, design-system.md, project.md, ops/deploy.md (history is not in git)
    assert int(after) - int(before) >= 4
    for target in ("context/architecture.md", "context/design-system.md"):
        assert git_log(meta, target).count(f"memory: write {target}") == 1


async def test_a_target_with_content_is_never_overwritten(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    arch = meta / "context" / "architecture.md"
    head = "---\nname: architecture\ndescription: mine\nupdated: 2026-01-01\n---\n"
    mine = head + "## Components\nMine\n"
    arch.write_text(mine, encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "commit", "-qam", "mine"], check=True)
    service, _, staging, _ = make_service(root, tmp_path, respond)
    plan = await service.plan()
    row = next(r for r in plan if r.target == "context/architecture.md")
    assert row.action == "merge"
    results = await service.apply()
    assert arch.read_text(encoding="utf-8") == mine
    result = next(r for r in results if r.target == "context/architecture.md")
    assert result.status == "staged"
    notes = staging.pending()
    assert notes and all(
        n["kind"] == "update" and n["target"] == "context/architecture.md" for n in notes
    )
    assert "workspace/acme-notes:old-context/architecture.md" in notes[0]["source"]


async def test_a_convert_row_on_a_target_filled_meanwhile_becomes_notes(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    service, _, staging, _ = make_service(root, tmp_path, respond)
    await service.plan()  # architecture.md is empty: action convert
    (meta / "context" / "architecture.md").write_text(
        "---\nname: architecture\ndescription: d\nupdated: 2026-01-01\n---\n## Components\nNew.\n",
        encoding="utf-8",
    )
    results = await service.apply()
    assert next(r for r in results if r.target == "context/architecture.md").status == "staged"
    assert "New." in (meta / "context" / "architecture.md").read_text(encoding="utf-8")
    assert staging.pending()


async def test_user_facts_are_proposals_and_todo_is_staged(tmp_path: Path) -> None:
    root = heap(tmp_path / "ws")
    meta = init_meta(root)
    roles = {"decisions": ("user-preferences", None), "architecture": ("todo", None)}

    def answers(prompt: str) -> str:
        if "Context sorter" in prompt:
            return answer_for(prompt, roles)
        return conversion("- Prefers short answers.\n- Open: ship it\n")

    service, _, staging, user = make_service(root, tmp_path, answers)
    user.ensure()
    await service.plan()
    results = await service.apply()
    statuses = {r.target: r.status for r in results if r.target != "-"}
    assert statuses["user:preferences.md"] == "proposed"
    assert statuses["memory/todo.md"] == "staged"
    proposals = user.pending()
    assert len(proposals) == 2 and all("(log:2026-" in p["args"]["line"] for p in proposals)
    assert "Prefers" not in (user.directory / "preferences.md").read_text(encoding="utf-8")
    assert any(n["target"] == "todo.md" for n in staging.pending())
    assert meta.is_dir()


async def test_invalid_conversion_and_refusals_are_reported_not_applied(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)

    def answers(prompt: str) -> str:
        if "Context sorter" in prompt:
            return answer_for(prompt, ROLES)
        if "Target: context/design-system.md" in prompt:
            return "not json"
        if "Target: memory/project.md" in prompt:
            return conversion("## Wrong\n- x (log:2026-11-14)\n")  # not the project schema
        return conversion("token = sk-abcdefghijklmnop\n")  # a secret

    service, _, _, _ = make_service(root, tmp_path, answers)
    await service.plan()
    before = (meta / "context" / "architecture.md").read_text(encoding="utf-8")
    results = {r.target: r for r in await service.apply() if r.status == "failed"}
    assert results["context/design-system.md"].detail.startswith("invalid answer")
    assert "rejected:schema" in results["memory/project.md"].detail
    assert "rejected:secret" in results["context/architecture.md"].detail
    assert (meta / "context" / "architecture.md").read_text(encoding="utf-8") == before


async def test_copy_never_overwrites_and_refuses_a_secret(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    write(meta / "ops" / "deploy.md", "# mine\n")
    write(tmp_path / "ws" / "acme-notes" / "ops" / "keys.md", "api_key = abcdef123456789\n")
    roles = {**ROLES, "keys": ("ops", None)}
    service, _, _, _ = make_service(root, tmp_path, lambda p: answer_for(p, roles))
    await service.plan()
    results = {r.source.split("/")[-1]: r for r in await service.apply()}
    assert (
        results["deploy.md"].status == "failed" and "not overwritten" in results["deploy.md"].detail
    )
    assert results["keys.md"].detail == "looks like it holds a secret"
    assert (meta / "ops" / "deploy.md").read_text(encoding="utf-8") == "# mine\n"
    assert not (meta / "ops" / "keys.md").exists()


async def test_an_edited_plan_is_what_runs_and_bad_targets_are_refused(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, respond)
    await service.plan()
    text = service.plan_file.read_text(encoding="utf-8")
    text = text.replace("| ops/deploy.md |", "| ../escape.md |")
    text = text.replace("context/design-system.md | convert", "context/roadmap.md | convert")
    service.plan_file.write_text(text, encoding="utf-8")
    results = await service.apply()
    escaped = next(r for r in results if r.target == "../escape.md")
    assert escaped.status == "failed" and "context/mockups/" in escaped.detail
    assert not (tmp_path / "escape.md").exists() and not (meta.parent / "escape.md").exists()
    assert "Calm" not in (meta / "context" / "design-system.md").read_text(encoding="utf-8")


async def test_a_source_changed_after_the_plan_is_not_applied(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, respond)
    await service.plan()
    write(tmp_path / "ws" / "acme-notes" / "old-context" / "architecture.md", "# changed\n")
    results = await service.apply()
    stale = next(r for r in results if r.source.endswith("old-context/architecture.md"))
    assert stale.status == "failed" and "changed since the plan" in stale.detail
    assert "changed" not in (meta / "context" / "architecture.md").read_text(encoding="utf-8")


async def test_apply_without_a_plan_is_an_error(tmp_path: Path) -> None:
    import pytest

    from chassis.gather.service import NoPlan

    root = acme(tmp_path / "ws")
    init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, respond)
    with pytest.raises(NoPlan):
        await service.apply()


async def test_apply_estimate_counts_one_call_per_convert_target(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, seen, _, _ = make_service(root, tmp_path, respond)
    await service.plan()
    calls = len(seen)
    estimate = service.estimate_apply()
    assert estimate.calls == 3 and estimate.tokens > 0  # project, architecture, design-system
    assert len(seen) == calls  # an estimate calls nothing


async def test_rerun_lists_only_new_or_changed_sources(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, seen, _, _ = make_service(root, tmp_path, respond)
    first = {i.source.label for i in service.scan()}
    await service.plan()
    await service.apply()
    assert {i.state for i in service.scan() if i.state not in ("skipped", "survey")} == set()
    meta_src = tmp_path / "ws" / "acme-notes"
    write(meta_src / "old-context" / "architecture.md", "# Architecture\nNow with a queue.\n")
    write(meta_src / "old-context" / "new-note.md", "# New\n")
    again = {
        i.source.label: i.state for i in service.scan() if i.state not in ("skipped", "survey")
    }
    assert again == {
        "workspace/acme-notes:old-context/architecture.md": "changed",
        "workspace/acme-notes:old-context/new-note.md": "new",
    }
    assert len(service.scan(everything=True)) == len(first) + 1
    calls = len(seen)
    rows = await service.plan()
    assert {r.source for r in rows} == set(again)
    assert len(seen) == calls + 1
    assert json.loads(service.plan_file.with_name("handled.json").read_text(encoding="utf-8"))


async def test_a_multi_line_description_is_cut_to_its_first_line(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    meta = init_meta(root)

    only_core = {
        "overview": ("area", "core"),
        "architecture": ("skip", None),
        "ui-ux": ("skip", None),
        "deploy": ("skip", None),
    }

    def answers(prompt: str) -> str:
        if "Context sorter" in prompt:
            return answer_for(prompt, only_core)
        return conversion(
            "- A service. (log:2026-11-14)\n", "  The architecture.\nSecond line.\n" + "x" * 300
        )

    service, _, _, _ = make_service(root, tmp_path, answers)
    await service.plan()
    results = await service.apply()
    assert [r for r in results if r.status == "failed"] == []
    text = (meta / "memory" / "areas" / "core.md").read_text(encoding="utf-8")
    assert "description: The architecture.\n" in text and "Second line" not in text


async def test_closed_specs_use_the_archive_layout_and_the_index(tmp_path: Path) -> None:
    root = heap(tmp_path / "ws")
    meta = init_meta(root)
    src = tmp_path / "ws" / "demo-notes"
    write(src / "specs" / "S-00001.md", "# S-00001\n\n- Status: done\n\nDone work.\n")
    env = {"GIT_COMMITTER_DATE": "2026-03-05T10:00:00", "GIT_AUTHOR_DATE": "2026-03-05T10:00:00"}
    subprocess.run(["git", "init", "-q", str(src)], check=True)
    subprocess.run(["git", "-C", str(src), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(src), "commit", "-qm", "x"], check=True, env={**os.environ, **env}
    )
    roles = {"S-00001": ("spec-closed", None)}
    service, _, _, _ = make_service(root, tmp_path, lambda p: answer_for(p, roles))
    await service.plan()
    results = await service.apply()
    done = next(r for r in results if r.source.endswith("specs/S-00001.md"))
    assert done.target == "specs/archive/2026-03/S-00001.md" and done.status == "done"
    index = (meta / "specs" / "archive" / "INDEX.md").read_text(encoding="utf-8")
    assert index.startswith("S-00001 — ") and index.endswith(" — 2026-03-05\n")
    assert (meta / "specs" / "archive" / "2026-03" / "S-00001.md").is_file()


async def test_ui_mockups_are_copied_next_to_the_ui_file_without_the_model(tmp_path: Path) -> None:
    root = heap(tmp_path / "ws")
    meta = init_meta(root)
    service, seen, _, _ = make_service(root, tmp_path)
    rows = {r.source.split(":", 1)[1]: r for r in await service.plan()}
    assert all("mock.png" not in p and "index.html" not in p for p in seen)
    html = rows["knowledge/ui-visual/index.html"]
    assert (html.action, html.target) == ("copy", "context/mockups/knowledge/ui-visual/index.html")
    assert not any("bak" in key or "huge" in key for key in rows)  # skipped, not planned
    await service.apply()
    assert (
        (meta / "context" / "mockups" / "design" / "mock.png").read_bytes().startswith(b"\x89PNG")
    )
    assert (meta / "context" / "mockups" / "knowledge" / "ui-visual" / "index.html").is_file()
    assert "context/mockups/design/mock.png" in git_log(meta, "context/mockups/design/mock.png")
