"""The app survey, user sources, a plan from nothing, closed specs, the estimate."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from gather_helpers import (
    answer_for,
    conversion,
    hash_tree,
    init_meta,
    make_service,
    repo_only,
    write,
)

from chassis import cli
from chassis.commands import context as context_cmd
from chassis.gather import survey
from chassis.gather.router import router
from chassis.gather.scan import scan

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t.t"]


def git(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def app_repo(ws: Path) -> Path:
    """A repo with no AI context: README, manifest, code, a vendored folder, some history."""
    root = ws / "shop"
    root.mkdir(parents=True)
    git(root, "init", "-q")
    write(root / "README.md", "# Shop\nSells socks.\n")
    write(root / "pyproject.toml", '[project]\nname = "shop"\n')
    write(root / "src" / "shop" / "app.py", "print('hi')\n")
    write(root / "src" / "shop" / "deep" / "deeper" / "x.py", "x = 1\n")
    write(root / "node_modules" / "lib" / "index.js", "x\n")
    write(root / "contract" / "openapi.json", '{"openapi": "3.1.0"}\n')
    git(root, "add", "-A")
    git(root, "commit", "-qm", "first cart")
    return root


def test_the_survey_is_always_listed_and_excludes_vendored_folders(tmp_path: Path) -> None:
    root = app_repo(tmp_path / "ws")
    found = {s.label: s for s in scan(root, init_meta(root), tmp_path / "claude")}
    text = found["app:survey"].text or ""
    assert found["app:survey"].hash == hashlib.sha256(text.encode()).hexdigest()
    for wanted in ("Sells socks", 'name = "shop"', "src/", "src/shop/app.py", "first cart"):
        assert wanted in text
    assert "openapi.json" in text and "node_modules" not in text and "deeper/" not in text


def test_the_survey_is_capped(tmp_path: Path) -> None:
    root = app_repo(tmp_path / "ws")
    for i in range(300):
        write(root / "docs" / f"f{i}.md", "x")
        git(root, "commit", "-q", "--allow-empty", "-m", "c" * 500)
    write(root / "README.md", "r" * 100_000)
    assert len(survey.build(root)) <= survey.MAX_CHARS + 20


async def test_a_repo_with_no_ai_context_gets_proposed_files(tmp_path: Path) -> None:
    root = app_repo(tmp_path / "ws")
    meta = init_meta(root)
    body = "## Purpose\n- Sells socks. (log:2026-11-14)\n"

    def respond(prompt: str) -> str:
        return conversion(body if "Target: memory/project.md" in prompt else "a fact\n")

    service, seen, _, _ = make_service(root, tmp_path, respond)
    assert service.estimate_plan().calls == 0
    rows = await service.plan()
    assert seen == []  # the proposal is made by rule: no model at plan time
    assert {(r.target, r.action, r.source) for r in rows} == {
        ("memory/project.md", "convert", "app:survey"),
        ("context/architecture.md", "convert", "app:survey"),
        ("context/data-schema.md", "convert", "app:survey"),
    }
    results = await service.apply()
    assert {r.status for r in results} == {"done"}, results
    assert all("Sells socks" in p for p in seen)  # the survey is what the writer got
    assert "Sells socks" in (meta / "memory" / "project.md").read_text(encoding="utf-8")
    assert service.scan()[0].state == "survey" and not service.little_context()
    assert await service.plan() == []  # nothing is proposed twice


async def test_a_stale_doc_is_weighed_against_the_survey(tmp_path: Path) -> None:
    root = app_repo(tmp_path / "ws")
    meta = init_meta(root)
    write(root / "docs" / "architecture.md", "# Architecture\nA Kafka cluster feeds the shop.\n")

    def respond(prompt: str) -> str:
        if "Context sorter" not in prompt:
            return conversion()
        assert '<chassis-data name="survey">' in prompt and "first cart" in prompt
        reason = "docs are stale: the code wins, no Kafka in the code"
        entry = {"id": "s1", "role": "architecture", "area": None, "reason": reason}
        return json.dumps({"sources": [entry]})

    service, seen, _, _ = make_service(root, tmp_path, respond)
    rows = await service.plan()
    assert [r.source for r in rows] == ["docs:architecture.md"]  # the survey is not a row
    assert "the code wins" in rows[0].reason
    await service.apply()
    convert = next(p for p in seen if "Context writer" in p)
    assert '<chassis-data name="survey">' in convert and "Kafka" in convert
    assert (meta / "context" / "architecture.md").read_text(encoding="utf-8")


def meta_with_specs(ws: Path) -> tuple[Path, Path]:
    root = ws / "demo-workspace"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    write(root / "README.md", "# App\n")
    write(root / "CLAUDE.md", "@../demo-notes\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    git(root, "checkout", "-q", "-b", "feature/S-00002-merged")
    git(root, "commit", "-q", "--allow-empty", "-m", "work")
    git(root, "checkout", "-q", "main")
    git(
        root,
        "merge",
        "-q",
        "--no-ff",
        "feature/S-00002-merged",
        "-m",
        "Merge branch 'feature/S-00002-merged'",
    )
    meta = ws / "demo-notes"
    write(
        meta / "specs" / "S-00001.md",
        "# S-00001 — Marked\n\n- Status: done — closed 2026-03-05 (merge abc1234)\n",
    )
    write(meta / "specs" / "S-00002.md", "# S-00002 — Merged\n\n- Status: open\n")
    write(meta / "specs" / "S-00003.md", "# S-00003 — Listed done\n\nBody.\n")
    write(meta / "specs" / "S-00004.md", "# S-00004 — Still open\n\nBody.\n")
    write(meta / "specs" / "A-0020.md", "# A-0020 — Other id\n")
    write(meta / "specs" / "INDEX.md", "# an old index\n")
    write(meta / "specs" / "README.md", "# How specs work\n")
    write(meta / "specs" / "SPEC_TEMPLATE.md", "# S-00000 — Title\n")
    write(meta / "todo.md", "- [x] S-00003 done\n- [ ] S-00004 later\n")
    return root, meta


async def test_closed_specs_are_archived_by_month_with_a_status_and_an_index(
    tmp_path: Path,
) -> None:
    root, src = meta_with_specs(tmp_path / "ws")
    meta = init_meta(root)
    roles = {"specs/": ("spec", None), "todo.md": ("todo", None)}
    service, _, _, _ = make_service(root, tmp_path, lambda p: answer_for(p, roles))
    before = hash_tree(src)
    rows = {r.source.split("/")[-1]: r for r in await service.plan()}
    assert rows["S-00001.md"].target == "specs/archive/2026-03/S-00001.md"
    assert "closed 2026-03-05 (merge abc1234)" in rows["S-00001.md"].reason
    assert (
        rows["S-00002.md"].target.startswith("specs/archive/")
        and "merge" in rows["S-00002.md"].reason
    )
    assert rows["S-00004.md"].target == "specs/S-00004.md"
    assert rows["A-0020.md"].target == "specs/A-0020.md"  # S-00002 is not A-0020
    assert rows["INDEX.md"].action == "skip"
    assert rows["README.md"].target == "specs/README.md" and rows["README.md"].action == "copy"
    assert rows["SPEC_TEMPLATE.md"].target == "specs/SPEC_TEMPLATE.md"
    await service.apply()
    assert (meta / "specs" / "README.md").read_text(encoding="utf-8") == "# How specs work\n"
    assert (meta / "specs" / "SPEC_TEMPLATE.md").is_file()
    assert hash_tree(src) == before  # the sources are untouched
    month = rows["S-00002.md"].target.split("/")[2]
    done = (meta / "specs" / "archive" / "2026-03" / "S-00001.md").read_text(encoding="utf-8")
    assert "- Status: done — closed 2026-03-05 (merge abc1234)" in done
    assert "- Status: done — closed" in (meta / rows["S-00002.md"].target).read_text(
        encoding="utf-8"
    )
    assert (meta / "specs" / "archive" / month / "S-00003.md").is_file()  # the todo lists it done
    assert "- Status: open\n" in (meta / "specs" / "S-00004.md").read_text(encoding="utf-8")
    index = (meta / "specs" / "INDEX.md").read_text(encoding="utf-8")
    assert "| S-00001 | Marked | done | 2026-03-05 | `archive/2026-03/S-00001.md` |" in index
    assert "| S-00004 | Still open | open |  | `S-00004.md` |" in index
    assert index.count("| S-00002 |") == 1 and "README" not in index and "TEMPLATE" not in index


def test_user_sources_are_listed_and_kept(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    meta = init_meta(root)
    notes = tmp_path / "notes"
    write(notes / "a.md", "# A\n")
    write(notes / "deep" / "b.txt", "b\n")
    write(notes / "pic.png", binary=True)
    write(tmp_path / "one.md", "# One\n")
    write(tmp_path / "one.py", "x = 1\n")
    found = {
        s.label: s
        for s in scan(
            root, meta, tmp_path / "claude", [notes, tmp_path / "one.md", tmp_path / "one.py"]
        )
    }
    assert {
        f"user:{notes.as_posix()}/a.md",
        f"user:{notes.as_posix()}/deep/b.txt",
        f"user:{tmp_path.as_posix()}/one.md",
    } <= set(found)
    assert not any("pic.png" in label or "one.py" in label for label in found)
    assert "app:survey" in found


def test_the_estimate_counts_the_survey_and_the_user_sources(tmp_path: Path) -> None:
    root = repo_only(tmp_path / "ws")
    init_meta(root)
    service, seen, _, _ = make_service(root, tmp_path)
    base = service.estimate_plan()
    write(tmp_path / "notes" / "a.md", "# A\n" + "words " * 400)
    service.set_sources([str(tmp_path / "notes")])
    more = service.estimate_plan()
    assert more.sources == base.sources + 1 and more.tokens > base.tokens
    survey_tokens = len(survey.build(root)) // 4
    assert base.tokens > survey_tokens  # the survey is in the prompt
    assert seen == []


def test_sources_route_and_cli(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    root = repo_only(tmp_path / "ws")
    init_meta(root)
    service, _, _, _ = make_service(root, tmp_path)
    app = FastAPI()
    app.state.gather = service
    app.include_router(router)
    client = TestClient(app)
    notes = write(tmp_path / "notes" / "a.md", "# A\n").parent
    put = client.put("/api/context/sources", json={"paths": [str(notes)]})
    assert put.json() == {"sources": [str(notes.resolve())]}
    body = client.get("/api/context/scan").json()
    assert body["sources"] == [str(notes.resolve())]
    assert any(i["label"] == f"user:{notes.resolve().as_posix()}/a.md" for i in body["items"])
    assert client.put("/api/context/sources", json={"paths": ["/no/such/path"]}).status_code == 422
    # the CLI adds to the kept list
    other = write(tmp_path / "b.md", "# B\n")
    monkeypatch.setattr(context_cmd, "build_service", lambda _r, _m: service)
    assert cli.main(["context", "scan", str(root), "--source", str(other)]) == 0
    assert service.user_sources() == [str(notes.resolve()), str(other.resolve())]


def test_an_empty_project_has_nothing_to_gather(tmp_path: Path) -> None:
    from chassis.init import init_project

    root = tmp_path / "empty"
    root.mkdir()
    init_project(root, new_repo=True)
    service, _, _, _ = make_service(root, tmp_path)
    assert not service.has_material() and not service.little_context()
    (root / "notes.md").write_text("some text\n", encoding="utf-8")
    assert service.has_material() and service.little_context()


def test_context_written_is_false_only_while_every_file_is_an_empty_template(
    tmp_path: Path,
) -> None:
    import shutil

    from chassis.gather.service import context_written
    from chassis.init import init_project

    root = tmp_path / "fresh"
    root.mkdir()
    init_project(root, new_repo=True)
    meta = root / ".chassis"
    assert context_written(meta) is False

    (meta / "context" / "architecture.md").write_text(
        "---\nname: architecture\n---\n## Components\nA calls B.\n", encoding="utf-8"
    )
    assert context_written(meta) is True

    (meta / "context" / "architecture.md").write_text(
        "---\nname: architecture\n---\n## Components\n", encoding="utf-8"
    )
    areas = meta / "memory" / "areas"
    areas.mkdir(exist_ok=True)
    (areas / "memory.md").write_text("- one fact [stated]\n", encoding="utf-8")
    assert context_written(meta) is True

    # an imported .chassis/ arrives with whatever the other machine had written
    imported = tmp_path / "imported"
    imported.mkdir()
    shutil.copytree(meta, imported / ".chassis")
    (imported / ".chassis" / "memory" / "project.md").write_text(
        "---\nname: project\n---\nThe shop, and why it exists.\n", encoding="utf-8"
    )
    assert context_written(imported / ".chassis") is True
