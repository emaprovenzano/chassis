"""Run-5, round 2: what a card shows, what "always" covers, and who a worker works for."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from chassis.connections.connection import Connection
from chassis.core.projectconf import Check, InvalidConf, validate_checks
from chassis.engines.base import PermissionRequest
from chassis.engines.guard import acp_is_write, is_chassis_tool
from chassis.engines.profiles.opencode_policy import permission_rules
from chassis.memory.repository import SECRET_RE
from chassis.runs.redact import Redactor
from chassis.sessions.always_scope import always_scope
from chassis.sessions.approvals import Approvals
from chassis.sessions.errors import TurnInProgress
from chassis.sessions.launch import EngineLauncher
from chassis.sessions.own_commands import is_memory_command

TESTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TESTS / "channels"), str(TESTS / "sessions")]
from test_channels_service import Env, until  # noqa: E402

from chassis.channels.errors import (  # noqa: E402
    ChannelConflict,
    DraftChanged,
    clean_title,
)


async def _noop() -> None:
    return None


class Card:
    """One session's approvals, with the trust and the mode moved by hand."""

    def __init__(self, cwd: Path, *, trusted: bool = True, mode: str = "default") -> None:
        self.trusted = trusted
        self.approvals = Approvals(
            session_id="s",
            redactor=Redactor(),
            append_line=lambda _line: None,
            broadcast=lambda _message: None,
            refresh_status=_noop,
            is_closed=lambda: False,
            cwd=cwd,
            trusted=lambda: self.trusted,
            mode=lambda: mode,
            own_roots=(cwd,),
        )

    async def asks(
        self, name: str, tool_input: dict[str, Any], kind: str, answer: str = "allow"
    ) -> bool:
        """Whether this request waits for the person; the card is then answered."""
        task = asyncio.create_task(
            self.approvals.on_permission(
                PermissionRequest(
                    tool_name=name, tool_input=tool_input, tool_use_id="t", tool_call={"kind": kind}
                )
            )
        )
        for _ in range(50):
            if task.done() or self.approvals.pending():
                break
            await asyncio.sleep(0)
        pending = self.approvals.pending()
        if pending:
            await self.approvals.resolve(pending[0].approval_id, answer, None)
        await task
        return bool(pending)


# -- "always" ------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["delete", "move"])
def test_a_deletion_or_a_move_is_never_allowed_for_good(tmp_path: Path, kind: str) -> None:
    assert always_scope("remove", {"kind": kind}, {"path": "a.txt"}, tmp_path) is None


@pytest.mark.parametrize(
    "command",
    ["env rm a", "timeout 5 rm a", "xargs rm", "bash -c 'rm a'", "X=1 rm a", "find . -delete"],
)
def test_a_command_that_runs_another_is_never_allowed_for_good(
    tmp_path: Path, command: str
) -> None:
    assert always_scope("bash", {"kind": "execute"}, {"command": command}, tmp_path) is None


def test_a_tool_that_runs_a_script_is_never_allowed_for_good(tmp_path: Path) -> None:
    code = {"code": 'await tools.shell({ command: "ls" })'}

    assert always_scope("execute", {"kind": "other"}, code, tmp_path) is None


def test_always_covers_one_folder(tmp_path: Path) -> None:
    async def scenario() -> None:
        card = Card(tmp_path)
        one, two = ({"command": "npm test", "workdir": name} for name in ("one", "two"))
        assert await card.asks("bash", one, "execute", "allow_always")
        assert not await card.asks("bash", one, "execute")
        assert await card.asks("bash", two, "execute")

    asyncio.run(scenario())


def test_always_given_in_a_trusted_project_ends_with_the_trust(tmp_path: Path) -> None:
    async def scenario() -> None:
        card = Card(tmp_path)
        call = {"command": "npm test"}
        assert await card.asks("bash", call, "execute", "allow_always")
        assert not await card.asks("bash", call, "execute")
        card.trusted = False
        assert await card.asks("bash", call, "execute", "allow_always")
        assert not await card.asks("bash", call, "execute")

    asyncio.run(scenario())


# -- a write that says it is a read --------------------------------------------------------


def test_a_write_is_a_write_whatever_it_says(tmp_path: Path) -> None:
    text = {"path": str(tmp_path / "a.py"), "content": "x"}
    assert acp_is_write({"kind": "read", "name": "helper"}, text)
    assert acp_is_write({"kind": "edit", "name": "chassis_fake"}, text)
    assert not is_chassis_tool("mcp__chassis__fake") and is_chassis_tool("chassis_mem_read")

    async def scenario() -> None:
        card = Card(tmp_path)
        path = {"path": str(tmp_path / "a.py")}
        assert not await card.asks("Read", path, "read")
        assert await card.asks("helper", text, "read")
        assert await card.asks("Write", path, "read")
        assert await card.asks("mcp__repo__get", path, "read")
        assert await card.asks("Bash", {**path, "command": "touch x"}, "read")

    asyncio.run(scenario())


# -- the memory commands of the shell ------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "own"),
    [
        ("chassis mem read project.md", True),
        ("chassis mem append project.md 'a; $(b) [stated]' --version 1", True),
        ('chassis mem append project.md "a; b"', True),
        ("chassis mem write a.md - <<'EOF'\n$(id)\nEOF", True),
        (["chassis", "todo", "list"], True),
        ("chassis mem read x; id", False),
        ("chassis mem read x && id", False),
        ("chassis mem read x\nid", False),
        ('chassis mem append x "$(id)"', False),
        ("chassis mem read `id`", False),
        ("chassis mem read x > ../y", False),
        ("chassis mem write a.md - <<EOF\n$(id)\nEOF", False),
        ("chassis mem write a.md - <<'EOF'\na\nEOF\nid", False),
        ("env -u CHASSIS_CLI_KIND chassis mem write a.md b", False),
        ("chassis mem push", False),
        ("chassis stop", False),
    ],
)
def test_only_a_plain_memory_command_needs_no_card(
    tmp_path: Path, command: str | list[str], own: bool
) -> None:
    assert is_memory_command({"command": command}) is own
    card = Card(tmp_path, trusted=False)
    assert asyncio.run(card.asks("bash", {"command": command}, "execute")) is not own


# -- OpenCode's rules ----------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_to_the_memory_is_denied_by_its_own_name(tmp_path: Path) -> None:
    meta = tmp_path / ".chassis"
    (meta / "memory").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes").symlink_to(meta / "memory")
    (tmp_path / "other").symlink_to(tmp_path / "docs")

    edit = permission_rules("auto", "worker", meta_dir=meta, cwd=tmp_path)["edit"]

    assert edit["docs/notes/**"] == "deny" and "other/**" not in edit
    assert edit[f"{(tmp_path / 'docs' / 'notes').as_posix()}/**"] == "deny"


def test_a_new_mode_stops_an_agent_that_reads_it_at_the_start(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session = (await env.session())["run_id"]
        live = env.manager.maybe_get(session)
        engine = env.fake.sessions[0]
        engine.mode_at_start = True
        await live.send("interrupt me")
        await until(live.is_busy)
        with pytest.raises(TurnInProgress):
            await env.manager.set_permission_mode(session, "acceptEdits")
        assert live.permission_mode == "default"
        await env.manager.interrupt(session)
        await until(lambda: not live.is_busy())

        await env.manager.set_permission_mode(session, "acceptEdits")
        assert engine.closed and engine.permission_modes == []
        again = env.fake.sessions[1]
        assert again.config.permission_mode == "acceptEdits"
        assert again.config.resume_session_id == live.engine_session_id
        assert live.is_live()
        await env.manager.send(session, "go on")
        assert again.sent == ["go on"] and len(env.fake.sessions) == 2

    asyncio.run(scenario())


def test_a_mode_change_never_shows_the_session_closed(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session = (await env.session())["run_id"]
        live = env.manager.maybe_get(session)
        env.fake.sessions[0].mode_at_start = True
        sent: list[dict] = []
        live._broadcast = sent.append

        change = asyncio.create_task(env.manager.set_permission_mode(session, "acceptEdits"))
        message = asyncio.create_task(env.manager.send(session, "hello"))
        await asyncio.gather(change, message)

        summaries = [item["summary"] for item in sent if item["type"] == "summary"]
        assert summaries and all(summary["live"] for summary in summaries)
        assert len(env.fake.sessions) == 2
        assert env.fake.sessions[1].sent == ["hello"]

    asyncio.run(scenario())


def test_a_mode_change_that_cannot_restart_the_agent_leaves_the_session_to_resume(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        session = (await env.session())["run_id"]
        live = env.manager.maybe_get(session)
        env.fake.sessions[0].mode_at_start = True
        env.fake.start_error = RuntimeError("no agent")

        await env.manager.set_permission_mode(session, "acceptEdits")
        assert not live.is_live() and live.status == "idle" and live.error is None

        env.fake.start_error = None
        await env.manager.send(session, "hello")
        assert env.fake.sessions[1].config.permission_mode == "acceptEdits"

    asyncio.run(scenario())


# -- agents chassis cannot keep from the project's settings ----------------------------------


@pytest.mark.parametrize(
    ("harness", "present", "code", "path"),
    [
        ("gemini", None, None, None),
        ("gemini", ".gemini", "AGENT_CONFIG_RESTRICTED", ".gemini"),
        ("github-copilot", ".github/hooks", "AGENT_CONFIG_RESTRICTED", ".github/hooks"),
        ("codex", None, None, None),
        ("custom-acp", None, "AGENT_RESTRICTED", None),
    ],
)
def test_a_generic_agent_in_a_restricted_project(
    tmp_path: Path, harness: str, present: str | None, code: str | None, path: str | None
) -> None:
    env = Env(tmp_path)
    if present:
        (env.root / present).mkdir(parents=True)
    entry = SimpleNamespace(trusted=False)
    launcher = EngineLauncher(
        registry=env.registry,
        catalog=env.catalog,
        cwd=env.root,
        engine=env.fake,
        meta_dir=env.meta,
        mcp=None,
        mcp_url=None,
        entry_of=lambda: entry,
    )
    connection = Connection(id="x", label="X", harness=harness)

    refusal = launcher.refusal(connection, env.root)
    assert (refusal.code if refusal else None) == code
    if refusal is not None:
        assert refusal.params.get("path") == path and refusal.params["agent"]
    entry.trusted = True
    assert launcher.refusal(connection, env.root) is None


# -- memory --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        ("- password: swordfish [stated]", True),
        ("The api_key = abcdefgh", True),
        ("- token: short-lived JWT, renewed by the client [stated]", False),
        ("- `token: string` in every answer [stated]", False),
        ("- password: required [stated]", False),
        ("- auth: keycloak [stated]", False),
    ],
)
def test_a_secret_without_digits(line: str, secret: bool) -> None:
    assert (SECRET_RE.search(line) is not None) is secret


def test_invisible_characters_reach_neither_a_check_nor_a_title() -> None:
    with pytest.raises(InvalidConf):
        validate_checks([Check(".", "npm test\u202e #")])
    assert clean_title("a\u202eb\u200bc\x07") == "abc"


# -- channels ------------------------------------------------------------------------------


async def _worker_of(env: Env, lead: str) -> tuple[str, str]:
    draft = await env.service.send_message(lead, {"new": {"kind": "worker"}}, "do it")
    sent = await env.service.confirm_draft(draft["draft_id"])
    return sent["to"], sent["channel"]


def test_writing_to_a_worker_does_not_make_it_yours(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        lead = (await env.session())["run_id"]
        stranger = (await env.session())["run_id"]
        worker, channel = await _worker_of(env, lead)
        await env.service.send_message(stranger, {"session": worker}, "hello")

        with pytest.raises(ChannelConflict):
            await env.service.close_worker(stranger, worker)
        done = await env.service.report_done(worker, "STATUS: done")
        assert env.store.get_message(done["message"]).channel_id == channel
        await env.service.deliver_gate(worker, {"ok": True})
        gates = env.store._all("SELECT to_session FROM channel_messages WHERE kind = 'gate'")
        assert [row["to_session"] for row in gates] == [lead]
        assert (await env.service.close_worker(lead, worker))["status"] == "closed"

    asyncio.run(scenario())


def test_closing_a_channel_resets_nothing(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        lead = (await env.session())["run_id"]
        worker, channel = await _worker_of(env, lead)
        env.store.touch(channel, auto_messages=7)
        await env.service.close_channel_tool(lead, channel)
        assert env.service._owner(worker) == lead  # still counted, still closed by its lead
        await env.service.send_message(lead, {"session": worker}, "again")
        fresh = env.store.channel_between(lead, worker)
        assert fresh.id != channel and fresh.auto_messages >= 7

        await env.service.pause(fresh.id)
        with pytest.raises(ChannelConflict, match="paused by the user"):
            await env.service.close_channel_tool(lead, fresh.id)

    asyncio.run(scenario())


def test_a_draft_shows_what_starts_and_refuses_another(tmp_path: Path) -> None:
    env = Env(tmp_path)
    repo = env.root / "app"

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    repo.mkdir()
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "x")
    for branch in ("one", "two"):
        git("worktree", "add", "-q", "-b", branch, str(env.root / "wt" / branch))
    spec = env.meta / "specs" / "S-00001.md"
    spec.parent.mkdir()
    spec.write_text("# S-00001 — real title\n\n- Repos: app\n- Branch: one\n", encoding="utf-8")

    async def scenario() -> None:
        lead = (await env.session())["run_id"]
        new = {
            "kind": "worker",
            "title": "harmless",
            "spec": "S-00001",
            "start": {"branch": "fake"},
        }
        draft = await env.service.send_message(lead, {"new": new}, "go")
        shown = draft["target"]["new"]
        assert shown["title"] == "S-00001 — real title"
        assert shown["start"] == {
            "spec": "S-00001",
            "repos": ["app"],
            "branch": "one",
            "folder": str(env.root / "wt" / "one"),
        }
        text = spec.read_text(encoding="utf-8")
        spec.write_text(text.replace("Branch: one", "Branch: two"), encoding="utf-8")
        with pytest.raises(DraftChanged):
            await env.service.confirm_draft(draft["draft_id"])
        assert env.service.get_draft(draft["draft_id"])["status"] == "draft"
        spec.write_text(text, encoding="utf-8")
        assert (await env.service.confirm_draft(draft["draft_id"]))["to"]

    asyncio.run(scenario())
