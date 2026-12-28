"""Scopes over real stdio: user memory is only ever changed by the user's confirmation."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from chassis.core import userdirs
from chassis.instructions import builtin
from chassis.memory.repository import StoreError
from chassis.memory.usermem import UserMemory

TOOLS = {
    "mem_list", "mem_read", "mem_search", "mem_write", "mem_str_replace", "mem_append",
    "mem_forget", "mem_note", "mem_pending", "spec_archive", "todo_list", "todo_add", "todo_move",
    "todo_prio",
}  # fmt: skip
SCOPED = {"mem_list", "mem_read", "mem_search", "mem_write", "mem_str_replace", "mem_append",
          "mem_forget"}  # fmt: skip


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture()
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "MEMORY.md").write_text("# index\n", encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-scope1"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    return meta


def snapshot(directory: Path) -> dict[str, str]:
    return {
        p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def run_session(meta: Path, scenario: Any) -> Any:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "chassis.cli", "mem", "mcp", "--meta-dir", str(meta)],
        env=dict(os.environ),
    )
    result: list[Any] = []

    async def go() -> None:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            init = await session.initialize()
            result.append(await scenario(session, init))

    anyio.run(go)
    return result[0]


async def call(session: ClientSession, tool: str, args: dict[str, Any]) -> tuple[bool, Any]:
    res = await session.call_tool(tool, args)
    return bool(res.is_error), json.loads(res.content[0].text)


def test_server_sends_the_built_in_instructions_and_every_tool_is_still_there(meta: Path) -> None:
    async def scenario(session: ClientSession, init: Any) -> tuple[set[str], dict[str, set[str]]]:
        listed = await session.list_tools()
        props = {t.name: set(t.input_schema.get("properties", {})) for t in listed.tools}
        return {t.name for t in listed.tools}, props | {"_instructions": {init.instructions or ""}}

    names, props = run_session(meta, scenario)
    assert names == TOOLS
    for tool in SCOPED:
        assert "scope" in props[tool], tool
    for tool in TOOLS - SCOPED:
        assert "scope" not in props[tool], tool
    (text,) = props["_instructions"]
    assert text == builtin() and "scope" in text


def test_both_scopes_are_listed_read_and_searched(meta: Path) -> None:
    async def scenario(session: ClientSession, _init: Any) -> dict[str, Any]:
        out: dict[str, Any] = {}
        _, out["all"] = await call(session, "mem_list", {})
        _, out["user"] = await call(session, "mem_list", {"scope": "user"})
        _, out["read"] = await call(session, "mem_read", {"path": "profile.md", "scope": "user"})
        _, out["search"] = await call(session, "mem_search", {"query": "Identity"})
        out["bad"] = await call(session, "mem_list", {"scope": "team"})
        out["default"] = await call(session, "mem_read", {"path": "MEMORY.md"})
        return out

    out = run_session(meta, scenario)
    assert {(i["scope"], i["path"]) for i in out["all"]} == {
        ("project", "MEMORY.md"), ("user", "profile.md"), ("user", "preferences.md"),
    }  # fmt: skip
    assert {i["scope"] for i in out["user"]} == {"user"}
    assert "## Identity" in out["read"]["body"] and out["read"]["version"]
    assert any(h["scope"] == "user" for h in out["search"])
    assert out["bad"][0] is True and out["bad"][1]["error"] == "bad_scope"
    assert out["default"][0] is False


def test_an_agent_write_to_user_memory_only_proposes(meta: Path) -> None:
    user = userdirs.user_memory_dir()

    async def scenario(session: ClientSession, _init: Any) -> dict[str, Any]:
        _, listing = await call(session, "mem_list", {"scope": "user"})
        version = next(i["version"] for i in listing if i["path"] == "profile.md")
        before = snapshot(user)
        head = git(user, "rev-parse", "HEAD")
        out: dict[str, Any] = {"before": before, "head": head, "version": version}
        for tool, args in [
            ("mem_append", {"path": "profile.md", "line": "- lives in Rome [stated]"}),
            ("mem_str_replace", {"path": "profile.md", "old": "## Identity", "new": "## Identity"}),
            ("mem_write", {"path": "preferences.md", "content": "x"}),
            ("mem_forget", {"path": "profile.md", "line_match": "## Environment"}),
        ]:
            args = {**args, "version": version, "scope": "user"}
            if tool == "mem_write":
                args["version"] = "0" * 64
            out[tool] = await call(session, tool, args)
        out["after"] = snapshot(user)
        out["head_after"] = git(user, "rev-parse", "HEAD")
        return out

    out = run_session(meta, scenario)
    append = out["mem_append"]
    assert append[0] is False and append[1]["status"] == "proposed"
    assert out["mem_str_replace"][1]["status"] == "proposed"
    assert out["before"] == out["after"] and out["head"] == out["head_after"]
    # the ones a real write would reject were refused at proposal time
    assert out["mem_write"][1]["error"] == "conflict"  # wrong version for preferences.md
    assert out["mem_forget"][1]["error"] == "rejected:schema"  # removes a section heading
    pending = UserMemory.default().pending()
    assert sorted(p["tool"] for p in pending) == ["append", "str_replace"]
    assert all(p["session_id"] is None for p in pending)


def test_confirm_applies_with_one_commit_reject_leaves_no_trace_stale_cannot_apply(
    meta: Path,
) -> None:
    async def scenario(session: ClientSession, _init: Any) -> list[int]:
        _, listing = await call(session, "mem_list", {"scope": "user"})
        version = next(i["version"] for i in listing if i["path"] == "profile.md")
        ids = []
        for line in ("- first fact [stated]", "- second fact [stated]", "- third fact [stated]"):
            _, res = await call(
                session,
                "mem_append",
                {"path": "profile.md", "line": line, "version": version, "scope": "user"},
            )
            ids.append(res["id"])
        return ids

    first, second, third = run_session(meta, scenario)
    user = UserMemory.default()
    base = snapshot(user.directory)
    commits = git(user.directory, "rev-list", "--count", "HEAD")

    # Reject: no trace in the files or the history
    user.reject(second)
    assert snapshot(user.directory) == base
    assert git(user.directory, "rev-list", "--count", "HEAD") == commits

    # Confirm: applied through the normal write, one commit, marked as confirmed by the user
    user.confirm(first)
    assert "- first fact [stated]" in (user.directory / "profile.md").read_text(encoding="utf-8")
    assert int(git(user.directory, "rev-list", "--count", "HEAD")) == int(commits) + 1
    assert "(confirmed by user)" in git(user.directory, "log", "-1", "--format=%s")
    assert "memory[user]" in git(user.directory, "log", "-1", "--format=%s")

    # The third was made against the old version: stale, cannot be applied
    assert [p["id"] for p in user.pending()] == [third]
    assert user.pending()[0]["stale"] is True
    with pytest.raises(StoreError) as exc:
        user.confirm(third)
    assert exc.value.code == "stale"
    assert user.pending() == []
    assert "third fact" not in (user.directory / "profile.md").read_text(encoding="utf-8")


def test_user_proposals_are_checked_like_real_writes(meta: Path) -> None:
    async def scenario(session: ClientSession, _init: Any) -> dict[str, Any]:
        _, listing = await call(session, "mem_list", {"scope": "user"})
        version = next(i["version"] for i in listing if i["path"] == "profile.md")
        out: dict[str, Any] = {}
        out["untagged"] = await call(
            session, "mem_append",
            {"path": "profile.md", "line": "- no tag", "version": version, "scope": "user"},
        )  # fmt: skip
        out["secret"] = await call(
            session, "mem_append",
            {"path": "profile.md", "line": "- key sk-abcdef123456 [stated]", "version": version,
             "scope": "user"},
        )  # fmt: skip
        out["schema"] = await call(
            session, "mem_str_replace",
            {"path": "profile.md", "old": "## Identity", "new": "## Whatever", "version": version,
             "scope": "user"},
        )  # fmt: skip
        out["stale"] = await call(
            session, "mem_append",
            {"path": "profile.md", "line": "- x [stated]", "version": "0" * 64, "scope": "user"},
        )  # fmt: skip
        out["other_file"] = await call(
            session, "mem_write",
            {"path": "topics/x.md", "content": "- a [stated]\n", "scope": "user"},
        )  # fmt: skip
        return out

    out = run_session(meta, scenario)
    assert out["untagged"][1]["error"] == "rejected:no_provenance"
    assert out["secret"][1]["error"] == "rejected:secret"
    assert out["schema"][1]["error"] == "rejected:schema"
    assert out["stale"][1]["error"] == "conflict"
    assert out["other_file"][1]["error"] == "bad_path"
    assert UserMemory.default().pending() == []


def test_project_scope_calls_work_unchanged_and_write_nothing_to_user_memory(meta: Path) -> None:
    async def scenario(session: ClientSession, _init: Any) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["write"] = await call(
            session, "mem_write", {"path": "topics/t.md", "content": "- a [stated]\n"}
        )
        _, listing = await call(session, "mem_list", {"scope": "project"})
        v = next(i["version"] for i in listing if i["path"] == "topics/t.md")
        out["append"] = await call(
            session, "mem_append", {"path": "topics/t.md", "line": "- b [stated]", "version": v}
        )
        out["note"] = await call(session, "mem_note", {"text": "remember"})
        out["todo"] = await call(session, "todo_list", {})
        return out

    user = userdirs.user_memory_dir()
    out = run_session(meta, scenario)
    before = snapshot(user)
    for key in ("write", "append", "note", "todo"):
        assert out[key][0] is False, key
    assert (meta / "memory" / "topics" / "t.md").read_text(encoding="utf-8").count("[stated]") == 2
    assert snapshot(user) == before
    assert "memory: write topics/t.md" in git(meta, "log", "--format=%s")
