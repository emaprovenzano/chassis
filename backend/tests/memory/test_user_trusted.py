"""A Trusted project's session applies user memory at once; the others propose."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from chassis.memory import history
from chassis.memory.usermem import UserMemory
from chassis.tools.registry import ToolContext, Tools, memory_context, merge


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture()
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "MEMORY.md").write_text("# index\n", encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-trust1"\n', encoding="utf-8", newline="\n"
    )
    return meta


@pytest.fixture()
def user() -> UserMemory:
    memory = UserMemory.default()
    memory.ensure()
    return memory


def ctx(meta: Path, user: UserMemory, trusted: Callable[[], bool] | None) -> ToolContext:
    base = memory_context(
        meta,
        meta.parent / "staging.sqlite",
        None,
        user,
        session_id="S-1",
        kind="worker",
        provider="conn-a",
    )
    return merge(base, trusted=trusted)


def test_a_trusted_session_changes_user_memory_at_once(meta: Path, user: UserMemory) -> None:
    version = user.store.read("profile.md")["version"]

    out = Tools(ctx(meta, user, lambda: True)).mem_append(
        "profile.md", "- lives in Rome [stated]", version, "user"
    )

    assert out["status"] == "applied"
    assert "- lives in Rome [stated]" in (user.directory / "profile.md").read_text(encoding="utf-8")
    assert user.pending() == []
    body = git(user.directory, "log", "-1", "--format=%b")
    assert "Chassis-Source: session" in body
    assert "Chassis-Session: S-1" in body
    assert "Chassis-Kind: worker" in body
    assert "Chassis-Provider: conn-a" in body
    assert history.source_of(body)["source"] == "session"


def test_a_restricted_append_with_a_section_applies_it_where_asked(
    meta: Path, user: UserMemory
) -> None:
    """The proposal keeps the section, and its apply puts the line there."""
    version = user.store.read("profile.md")["version"]

    out = Tools(ctx(meta, user, lambda: False)).mem_append(
        "profile.md", "- from a proposal [stated]", version, "user", "Tools and accounts"
    )

    assert out["status"] == "proposed"
    user.confirm(out["id"])
    text = (user.directory / "profile.md").read_text(encoding="utf-8")
    assert "## Tools and accounts\n- from a proposal [stated]" in text
    assert text.index("- from a proposal [stated]") < text.index("## Expertise")


def test_a_confirm_from_the_ui_still_says_ui(meta: Path, user: UserMemory) -> None:
    version = user.store.read("profile.md")["version"]
    proposed = Tools(ctx(meta, user, lambda: False)).mem_append(
        "profile.md", "- from a proposal [stated]", version, "user"
    )
    assert proposed["status"] == "proposed"

    user.confirm(proposed["id"])

    body = git(user.directory, "log", "-1", "--format=%b")
    assert "Chassis-Source: ui" in body
    assert history.source_of(body)["source"] == "ui"


def test_an_untrusted_session_only_proposes(meta: Path, user: UserMemory) -> None:
    before = (user.directory / "profile.md").read_text(encoding="utf-8")
    version = user.store.read("profile.md")["version"]

    out = Tools(ctx(meta, user, lambda: False)).mem_append(
        "profile.md", "- lives in Rome [stated]", version, "user"
    )

    assert out["status"] == "proposed"
    assert (user.directory / "profile.md").read_text(encoding="utf-8") == before
    assert [p["tool"] for p in user.pending()] == ["append"]


def test_without_a_trusted_rule_it_only_proposes(meta: Path, user: UserMemory) -> None:
    version = user.store.read("profile.md")["version"]

    out = Tools(ctx(meta, user, None)).mem_append(
        "profile.md", "- lives in Rome [stated]", version, "user"
    )

    assert out["status"] == "proposed"
    assert [p["tool"] for p in user.pending()] == ["append"]


def test_trust_is_asked_at_call_time(meta: Path, user: UserMemory) -> None:
    state = {"trusted": False}
    tools = Tools(ctx(meta, user, lambda: state["trusted"]))
    version = user.store.read("profile.md")["version"]

    assert (
        tools.mem_append("profile.md", "- first [stated]", version, "user")["status"] == "proposed"
    )
    state["trusted"] = True
    version = user.store.read("profile.md")["version"]

    assert (
        tools.mem_append("profile.md", "- second [stated]", version, "user")["status"] == "applied"
    )
    assert "- second [stated]" in (user.directory / "profile.md").read_text(encoding="utf-8")
