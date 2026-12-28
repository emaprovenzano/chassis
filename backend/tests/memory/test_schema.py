"""Fixed-schema files: user profile/preferences and project.md, both languages."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.core.userdirs import UI_LANGUAGES
from chassis.memory import schema
from chassis.memory.repository import MemoryStore, StoreError

CASES = [("user", "profile.md"), ("user", "preferences.md"), ("project", "project.md")]


def template_in(scope: str, rel: str, language: str) -> str:
    """The template (always English) with the headings of an old project in *language*."""
    text = schema.template(scope, rel)
    pairs = zip(
        schema.SCHEMAS[(scope, rel)]["en"], schema.SCHEMAS[(scope, rel)][language], strict=True
    )
    for english, other in pairs:
        text = text.replace(f"## {english}\n", f"## {other}\n")
    return text


@pytest.mark.parametrize(("scope", "rel"), CASES)
def test_templates_are_english_and_follow_their_schema(scope: str, rel: str) -> None:
    text = schema.template(scope, rel)
    assert schema.violations(scope, rel, text) == []
    assert f"## {schema.SCHEMAS[(scope, rel)]['en'][0]}" in text


@pytest.mark.parametrize(("scope", "rel"), CASES)
def test_the_italian_headings_of_old_projects_are_still_accepted(scope: str, rel: str) -> None:
    assert schema.violations(scope, rel, template_in(scope, rel, "it")) == []


@pytest.mark.parametrize(("scope", "rel"), CASES)
@pytest.mark.parametrize("language", ["en", "it"])
def test_unknown_and_missing_sections_are_rejected(scope: str, rel: str, language: str) -> None:
    headings = schema.SCHEMAS[(scope, rel)][language]
    template = template_in(scope, rel, language)
    unknown = template + "\n## Extra\n"
    missing = template.replace(f"## {headings[0]}\n", "")
    doubled = template + f"\n## {headings[0]}\n"
    for bad in (unknown, missing, doubled):
        assert schema.violations(scope, rel, bad), bad


def test_every_schema_has_its_headings_in_each_ui_language() -> None:
    assert all(set(by_language) == set(UI_LANGUAGES) for by_language in schema.SCHEMAS.values())
    assert schema.LANGUAGES is UI_LANGUAGES


def test_mixing_the_two_languages_is_rejected() -> None:
    text = schema.template("user", "preferences.md").replace("## Safety", "## Sicurezza")
    assert schema.violations("user", "preferences.md", text)


def test_fact_lines_before_the_first_section_are_rejected() -> None:
    text = schema.template("project", "project.md").replace(
        "---\n## Purpose", "---\n- stray fact [stated]\n## Purpose"
    )
    problems = schema.violations("project", "project.md", text)
    assert any("before the first section" in p for p in problems)


def test_files_without_a_schema_are_free() -> None:
    assert schema.violations("project", "topics/x.md", "## Anything\n- a [stated]\n") == []
    assert schema.violations("project", "profile.md", "- old style [stated]\n") == []


def test_the_store_enforces_the_schema_on_project_md(tmp_path: Path) -> None:
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    subprocess.run(["git", "-C", str(meta), "init", "-q"], check=True)
    store = MemoryStore(meta, tmp_path / "lock")
    good = schema.template("project", "project.md")
    store.write("project.md", good)
    version = store.read("project.md")["version"]

    store.append("project.md", "- a fact [stated]", version)
    new_version = store.read("project.md")["version"]
    with pytest.raises(StoreError) as exc:
        store.str_replace("project.md", "## Purpose", "## Parts", new_version)
    assert exc.value.code == "rejected:schema"
    with pytest.raises(StoreError) as forgotten:
        store.forget("project.md", "## Purpose", new_version)
    assert forgotten.value.code == "rejected:schema"
    with pytest.raises(StoreError) as bad_write:
        store.write("project.md", "no sections here\n", new_version)
    assert bad_write.value.code == "rejected:schema"


def test_project_md_is_the_vision_only_and_the_old_three_sections_still_read() -> None:
    new = schema.template("project", "project.md")
    assert "## Purpose" in new and "## Components" not in new and "conventions" not in new.lower()
    assert schema.violations("project", "project.md", new) == []
    old = "## Purpose\n\n## Components\n\n## Project conventions\n"
    problems = schema.violations("project", "project.md", old)
    assert any("unknown section" in problem for problem in problems)
    assert schema.violations("project", "project.md", "## Purpose\n\n## Parts\n") != []


def test_check_says_once_that_an_old_project_md_holds_more_than_the_vision(tmp_path: Path) -> None:
    from chassis.memory import check

    memory = tmp_path / "memory"
    memory.mkdir()
    (memory / "project.md").write_text(
        "---\nname: project\ntype: project\ndescription: d\nupdated: 2026-01-01\n---\n"
        "## Purpose\n- a (log:2026-01-01)\n\n## Components\n- b (log:2026-01-01)\n\n"
        "## Project conventions\n",
        encoding="utf-8",
    )
    problems = [p["problem"] for p in check.check_directory(memory, "project")]
    assert any("holds more than the vision" in p for p in problems)
    (memory / "project.md").write_text(schema.template("project", "project.md"), encoding="utf-8")
    assert check.check_directory(memory, "project") == []
