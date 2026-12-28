"""The project ``context/`` folder: written by init, accepted by the memory store."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.init import init_project, plan_init
from chassis.init import plan as init_plan
from chassis.memory import service
from chassis.memory.context import CONTEXT_FILES
from chassis.memory.history import undo
from chassis.memory.repository import MemoryStore, StoreError
from chassis.memory.service import MemoryStack
from chassis.tools.registry import REASONING, WORKER, ToolContext, memory_context, tools_for

NAMES = sorted(CONTEXT_FILES)


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "work" / "shop"
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def test_init_writes_the_five_files_with_headings_only(repo: Path) -> None:
    init_project(repo)
    meta = repo / ".chassis"

    assert sorted(p.name for p in (meta / "context").iterdir()) == NAMES
    text = (meta / "context" / "architecture.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: architecture\ndescription: ")
    assert "\n## Components\n" in text and "- " not in text.split("---\n", 2)[2]
    assert (meta / ".gitignore").read_text(encoding="utf-8").split() == [
        "history/",
        "instructions.md",
    ]
    index = (meta / "memory" / "MEMORY.md").read_text(encoding="utf-8")
    assert all(f"`context/{name}`" in index for name in NAMES)
    assert "context/architecture.md" in git(meta, "ls-files")


def test_init_on_an_existing_meta_adds_only_the_missing_files(repo: Path) -> None:
    init_project(repo)
    meta = repo / ".chassis"
    kept = meta / "context" / "roadmap.md"
    kept.write_text("mine\n", encoding="utf-8")
    (meta / "context" / "design-system.md").unlink()
    (meta / ".gitignore").write_text("instructions.md\n", encoding="utf-8")
    index_before = (meta / "memory" / "MEMORY.md").read_text(encoding="utf-8")

    plan = plan_init(repo)
    shown = " ".join(f"{Path(s.path).as_posix()} {s.note}" for s in plan.steps)
    assert "context/design-system.md" in shown and "history/" in shown
    assert "roadmap.md" not in shown
    assert not (meta / "context" / "design-system.md").exists()  # a plan changes nothing

    init_project(repo)
    assert kept.read_text(encoding="utf-8") == "mine\n"
    assert (meta / "context" / "design-system.md").is_file()
    assert (meta / ".gitignore").read_text(encoding="utf-8").split() == [
        "instructions.md",
        "history/",
    ]
    assert (meta / "memory" / "MEMORY.md").read_text(encoding="utf-8") == index_before
    assert plan_init(repo).changes == []


@pytest.fixture
def meta(repo: Path) -> Path:
    init_project(repo)
    return repo / ".chassis"


def test_writes_under_context_need_no_fact_tags_and_a_version(meta: Path) -> None:
    store = MemoryStore(meta)
    version = store.read("context/architecture.md")["version"]

    store.str_replace(
        "context/architecture.md", "## Boundaries\n", "## Boundaries\nPlain prose.\n", version
    )

    assert "Plain prose." in (meta / "context" / "architecture.md").read_text(encoding="utf-8")
    assert git(meta, "log", "-1", "--format=%s") == "memory: str_replace context/architecture.md\n"
    with pytest.raises(StoreError) as stale:
        store.str_replace("context/architecture.md", "Plain", "Rich", version)
    assert stale.value.code == "conflict"
    # the fact-tag rule is for facts: an untagged bullet is fine here, not in memory/
    fresh = store.read("context/roadmap.md")["version"]
    store.append("context/roadmap.md", "Phase one: skeleton", fresh)
    with pytest.raises(StoreError) as untagged:
        store.append("project.md", "no tag", store.read("project.md")["version"])
    assert untagged.value.code == "rejected:no_provenance"


def test_context_keeps_the_secret_filter_and_the_path_limits(meta: Path) -> None:
    store = MemoryStore(meta)
    version = store.read("context/roadmap.md")["version"]
    with pytest.raises(StoreError) as secret:
        store.append("context/roadmap.md", "token: abcdef123456789", version)
    assert secret.value.code == "rejected:secret"
    for bad in ("context/../chassis.toml", "context/x.txt"):
        with pytest.raises(StoreError):
            store.write(bad, "x\n")
    store.write("context/notes.md", "# new\n")  # a new context file is allowed


def test_listing_shows_context_files_in_their_own_group(meta: Path) -> None:
    (meta / "context" / "ui-mockup.html").write_text("<html></html>\n", encoding="utf-8")
    store = MemoryStore(meta)
    groups = {e["path"]: e["group"] for e in store.list()}
    assert groups["context/architecture.md"] == "context"
    assert groups["context/ui-mockup.html"] == "context"
    assert groups["project.md"] == "project"
    hits = store.search("Components")
    assert any(h["path"] == "context/architecture.md" for h in hits)

    stack = MemoryStack.create(meta, meta.parent / "staging.sqlite", meta.parent)
    rows = {f["path"]: f["group"] for f in service.listing(stack)["files"]}
    assert rows["context/roadmap.md"] == "context" and rows["todo.md"] == "todo"
    assert service.file_view(stack, "context/roadmap.md")["frontmatter"]["name"] == "roadmap"


def test_undo_reverts_a_context_write(meta: Path) -> None:
    store = MemoryStore(meta)
    store.str_replace(
        "context/roadmap.md", "## Phases\n", "## Phases\nOne.\n",
        store.read("context/roadmap.md")["version"],
    )  # fmt: skip
    stack = MemoryStack.create(meta, meta.parent / "staging.sqlite", meta.parent)
    top = service.history(stack, 5)[0]
    assert top["files"] == ["context/roadmap.md"] and top["undoable"]

    undo(meta, top["sha"], stack.lock_path)

    assert "One." not in (meta / "context" / "roadmap.md").read_text(encoding="utf-8")


def test_a_worker_has_no_write_tool_for_context(meta: Path) -> None:
    ctx = memory_context(meta, meta.parent / "staging.sqlite", kind=WORKER)
    assert not {"mem_write", "mem_str_replace", "mem_append"} & set(tools_for(ctx))
    assert "mem_write" in tools_for(ToolContext(meta_dir=meta, store=ctx.store, kind=REASONING))


def test_new_init_has_design_system_and_no_ui_ux(repo: Path) -> None:
    init_project(repo)
    folder = repo / ".chassis" / "context"
    text = (folder / "design-system.md").read_text(encoding="utf-8")
    assert "name: design-system" in text and "updated:" in text
    for heading in ("## Principles", "## Tokens", "### Colour", "### Motion", "## Components",
                    "## Patterns", "## Do / Don't", "## Mockups"):  # fmt: skip
        assert heading in text
    assert not (folder / "ui-ux.md").exists()


def test_the_onboarding_message_names_every_context_file() -> None:
    """The suggested first message (frontend strings) lists what ``.chassis/context/`` holds: a
    file added to CONTEXT_FILES must be named there too, in both languages."""
    import json
    from pathlib import Path

    from chassis.memory.context import CONTEXT_FILES

    words = {
        "en": {
            "architecture.md": "architecture",
            "conventions.md": "conventions",
            "data-schema.md": "data schema",
            "design-system.md": "design system",
            "product-rules.md": "product rules",
            "roadmap.md": "roadmap",
        },
        "it": {
            "architecture.md": "architettura",
            "conventions.md": "convenzioni",
            "data-schema.md": "schema dei dati",
            "design-system.md": "design system",
            "product-rules.md": "regole di prodotto",
            "roadmap.md": "roadmap",
        },
    }
    lang = Path(__file__).resolve().parents[3] / "frontend" / "src" / "libs" / "lang"
    for code, names in words.items():
        assert set(names) == set(CONTEXT_FILES)
        text = json.loads((lang / code / "onboarding.json").read_text(encoding="utf-8"))
        message = text["done"]["messageFiles"]
        assert "`project.md`" in message
        for word in names.values():
            assert word in message, (code, word)
