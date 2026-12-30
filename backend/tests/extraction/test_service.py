"""When an extraction runs and where its result goes, with a scripted engine."""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pytest
from extraction_helpers import (
    TAG,
    ScriptedSession,
    acp,
    agent,
    good_answer,
    tool,
    turn,
    turn_end,
    user,
    write_log,
)

from chassis.engines.base import PermissionRequest
from chassis.extraction.service import ExtractionService, cheapest, choose_model
from chassis.memory.repository import MemoryStore
from chassis.memory.staging import StagingQueue

SESSION = "S-20261113-100000-ab12"
NOW = datetime(2026, 11, 13, 11, 30)


@dataclass
class World:
    root: Path
    answer: str = ""
    busy: set[str] = field(default_factory=set)
    sessions: list[ScriptedSession] = field(default_factory=list)
    gate: asyncio.Event | None = None
    fail: bool = False
    starts: int = 0
    running: int = 0
    max_running: int = 0

    @property
    def runs(self) -> Path:
        return self.root / "state" / "runs"

    @property
    def meta(self) -> Path:
        return self.root / "meta"

    @property
    def config(self) -> Path:
        return self.root / "config.toml"

    async def open_engine(self, connection: str, model: str, cwd: Path) -> ScriptedSession:
        self.starts += 1
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        session = ScriptedSession(self.answer, fail=self.fail, gate=self.gate)
        original = session.close

        async def close() -> None:
            self.running -= 1
            await original()

        session.close = close  # type: ignore[method-assign]
        self.sessions.append(session)
        return session


@pytest.fixture()
def world(tmp_path: Path) -> World:
    found = World(tmp_path, answer=good_answer(f"Chose ACP for all engines {TAG}"))
    found.runs.mkdir(parents=True)
    (found.meta / "memory").mkdir(parents=True)
    (found.meta / "memory" / "MEMORY.md").write_text("# index\n", encoding="utf-8")
    return found


def service(world: World, **kw) -> ExtractionService:
    state = world.root / "state"
    return ExtractionService(
        runs_dir=world.runs,
        state_dir=state,
        meta_dir=world.meta,
        staging=StagingQueue(state / "staging.sqlite"),
        store=MemoryStore(world.meta, state / "memory.lock"),
        config_file=world.config,
        choose=lambda _c, _m: ("conn", "model"),
        open_engine=world.open_engine,
        is_busy=lambda sid: sid in world.busy,
        settle_s=0.01,
        now=lambda: NOW,
        **kw,
    )


def log(world: World, *turns: list, append: bool = False) -> None:
    write_log(world.runs / f"{SESSION}.jsonl", [e for t in turns for e in t], append=append)


async def test_a_valid_answer_queues_notes_with_their_source_and_writes_the_summary(
    world: World,
) -> None:
    svc = service(world)
    log(world, turn("decide", "ok, ACP", "Read a"), turn("go on", "done", "Run b"))

    outcome = await svc.extract(SESSION, "closed")

    assert (outcome.status, outcome.notes) == ("done", 1)
    [note] = svc._staging.pending()
    assert (note["kind"], note["status"], note["source"], note["session_id"]) == (
        "remember", "pending", f"extraction/{SESSION}", SESSION,
    )  # fmt: skip
    summary = world.meta / "history" / "sessions" / f"2026-11-13-{SESSION}.md"
    text = summary.read_text(encoding="utf-8")
    assert "## Request\nr" in text and "## Next steps\nn" in text and "1 notes queued" in text
    prompt = world.sessions[0].sent[0]
    assert "decide" in prompt and "go on" in prompt and "# index" in prompt


async def test_a_note_that_names_a_file_is_an_update(world: World) -> None:
    world.answer = good_answer(f"The port is 8765 {TAG}", target="topics/ops.md")
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    await svc.extract(SESSION, "closed")

    assert [(n["kind"], n["target"]) for n in svc._staging.pending()] == [
        ("update", "topics/ops.md")
    ]


async def test_an_invalid_answer_retries_once_before_skipping_the_part(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.extraction.service import RETRY_AFTER_S

    world.answer = "sorry, I cannot"
    clock = [0.0]
    svc = service(world, clock=lambda: clock[0])
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    with caplog.at_level("WARNING"):
        first = await svc.extract(SESSION, "closed")

    assert first.status == "invalid"
    assert svc._cursors.get(SESSION) == 0
    assert svc._retry_at[SESSION] == RETRY_AFTER_S
    assert svc._invalid_at[SESSION] == 0
    assert svc._staging.pending() == []
    assert not (world.meta / "history").exists()

    with caplog.at_level("WARNING"):
        second = await svc.extract(SESSION, "closed")

    end = len((world.runs / f"{SESSION}.jsonl").read_text(encoding="utf-8").splitlines())
    assert second.status == "invalid"
    assert svc._cursors.get(SESSION) == end
    assert SESSION not in svc._invalid_at
    dropped = [r for r in caplog.records if getattr(r, "event", "") == "run.dropped"]
    assert dropped and "invalid twice" in dropped[0].getMessage()
    assert (await svc.extract(SESSION, "closed")).status == "skipped:nothing new"
    assert world.starts == 2


async def test_a_done_run_after_one_invalid_clears_the_mark(world: World) -> None:
    world.answer = "sorry, I cannot"
    clock = [0.0]
    svc = service(world, clock=lambda: clock[0])
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    assert (await svc.extract(SESSION, "closed")).status == "invalid"
    assert SESSION in svc._invalid_at

    world.answer = good_answer(f"Chose ACP for all engines {TAG}")
    clock[0] = 10_000.0
    outcome = await svc.extract(SESSION, "closed")

    assert outcome.status == "done"
    assert SESSION not in svc._invalid_at
    assert SESSION not in svc._retry_at
    assert len(svc._staging.pending()) == 1


async def test_a_dropped_observation_is_logged_and_counted(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.answer = json.dumps(
        {
            "observations": [
                {"type": "decision", "text": f"Good one {TAG}", "target": None},
                {"type": "decision", "text": "x" * 301 + f" {TAG}", "target": None},
                {"type": "decision", "text": f"Good two {TAG}", "target": None},
            ],
            "summary": {
                k: "x" for k in ("request", "investigated", "learned", "completed", "next_steps")
            },
        }
    )
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    with caplog.at_level("INFO"):
        outcome = await svc.extract(SESSION, "closed")

    assert outcome.status == "done" and outcome.notes == 2
    dropped = [r for r in caplog.records if getattr(r, "event", "") == "observation.dropped"]
    assert dropped and "text is too long" in dropped[0].getMessage()
    done = [r for r in caplog.records if getattr(r, "event", "") == "run.done"]
    assert done and "dropped=1" in done[0].getMessage()


async def test_a_permission_request_during_extraction_is_denied(world: World) -> None:
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    await svc.extract(SESSION, "closed")

    handler = world.sessions[0].handler
    assert handler is not None
    decision = await handler(
        PermissionRequest(tool_name="bash", tool_input={"command": "rm -rf ."}, tool_use_id="t1")
    )
    assert decision.behavior == "deny"
    assert "no tools" in decision.message


async def test_the_extractor_file_list_leaves_the_index_out(world: World) -> None:
    (world.meta / "memory" / "profile.md").write_text(
        "- Works on Linux [stated]\n", encoding="utf-8", newline="\n"
    )
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    await svc.extract(SESSION, "closed")

    prompt = world.sessions[0].sent[0]
    files = prompt.split('<chassis-data name="memory-files">')[1].split("</chassis-data>")[0]
    assert "- profile.md:" in files and "MEMORY.md" not in files


async def test_a_note_with_a_secret_is_dropped_alone(world: World) -> None:
    world.answer = good_answer(f"Deploy uses token: abcdef123456789 {TAG}", f"Fine fact {TAG}")
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    outcome = await svc.extract(SESSION, "closed")

    assert outcome.notes == 1
    assert [n["text"] for n in svc._staging.pending()] == [f"Fine fact {TAG}"]


async def test_short_sessions_and_sessions_without_tools_are_skipped_when_idle(
    world: World,
) -> None:
    svc = service(world)
    log(world, turn("one only", "a", "ls"))
    assert (await svc.extract(SESSION, "idle")).status == "skipped:too small"

    log(world, turn("no", "tools"), turn("at", "all"), append=True)
    # three turns now, but the cursor never moved and the log has tools: runs
    assert (await svc.extract(SESSION, "idle")).status == "done"

    other = "S-2"
    write_log(world.runs / f"{other}.jsonl", [*turn("a", "b"), *turn("c", "d")])
    assert (await svc.extract(other, "idle")).status == "skipped:too small"
    assert world.starts == 1


@pytest.mark.parametrize("reason", ["closed", "stop"])
async def test_a_one_turn_chat_session_is_extracted_at_close_and_stop(
    world: World, reason: str
) -> None:
    log(world, turn("shall we use ACP?", "yes, ACP for all"))  # no tool call
    svc = service(world)

    assert (await svc.extract(SESSION, reason)).status == "done"
    assert world.starts == 1


async def test_a_session_with_no_complete_turn_is_still_not_extracted_at_close(
    world: World,
) -> None:
    log(world, [user("hello")])
    world.busy.add(SESSION)
    svc = service(world)

    assert (await svc.extract(SESSION, "closed")).status == "skipped:unfinished"
    assert world.starts == 0


async def test_the_cursor_means_only_the_new_part_is_read_next_time(world: World) -> None:
    svc = service(world)
    log(world, turn("first topic", "a", "ls"), turn("second", "b", "ls"))
    await svc.extract(SESSION, "idle")
    log(world, turn("later topic", "c", "ls"), turn("again", "d", "ls"), append=True)

    await svc.extract(SESSION, "idle")

    second = world.sessions[1].sent[0]
    assert "later topic" in second and "first topic" not in second
    assert (await svc.extract(SESSION, "idle")).status == "skipped:nothing new"
    assert world.starts == 2


async def test_it_can_be_turned_off(world: World) -> None:
    world.config.write_text('[memory]\nextraction = "off"\n', encoding="utf-8")
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    assert (await svc.extract(SESSION, "closed")).status == "off"
    assert world.starts == 0
    assert svc.idle_seconds() is None


async def test_min_turns_and_idle_minutes_come_from_the_config(world: World) -> None:
    world.config.write_text(
        "[memory]\nextraction_min_turns = 1\nextraction_idle_minutes = 5\n", encoding="utf-8"
    )
    svc = service(world)
    log(world, turn("one only", "a", "ls"))

    assert (await svc.extract(SESSION, "closed")).status == "done"
    assert svc.idle_seconds() == 300.0


async def test_one_extraction_at_a_time_and_requests_for_a_session_collapse(
    world: World,
) -> None:
    world.gate = asyncio.Event()
    svc = service(world)
    for name in ("S-a", "S-b"):
        write_log(world.runs / f"{name}.jsonl", [*turn("a", "b", "ls"), *turn("c", "d", "ls")])

    svc.request("S-a", "closed")
    svc.request("S-a", "idle")  # already queued
    svc.request("S-b", "closed")
    await asyncio.sleep(0.05)
    assert world.running == 1
    world.gate.set()
    await svc.wait_idle()

    assert world.starts == 2 and world.max_running == 1


async def test_a_turn_in_flight_is_waited_for(world: World) -> None:
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    world.busy.add(SESSION)
    task = asyncio.create_task(svc.extract(SESSION, "report_done"))
    await asyncio.sleep(0.05)
    assert world.starts == 0
    world.busy.clear()

    assert (await task).status == "done"


async def test_a_failed_run_is_retried_only_after_a_pause(world: World) -> None:
    world.fail = True
    clock = [0.0]
    svc = service(world, clock=lambda: clock[0])
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    assert (await svc.extract(SESSION, "closed")).status == "failed"
    cursor = svc._cursors.get(SESSION)
    svc.request(SESSION, "idle")
    await svc.wait_idle()
    assert world.starts == 1 and cursor == 0
    clock[0] = 10_000.0
    world.fail = False
    svc.request(SESSION, "idle")
    await svc.wait_idle()

    assert world.starts == 2 and len(svc._staging.pending()) == 1


async def test_an_engine_that_cannot_start_is_a_failed_run(world: World) -> None:
    async def broken(connection: str, model: str, cwd: Path):
        raise RuntimeError("no such connection")

    svc = service(world)
    svc._open_engine = broken
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    assert (await svc.extract(SESSION, "closed")).status == "failed"


async def test_nothing_is_written_to_the_memory_by_the_extraction(world: World) -> None:
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    before = sorted(p.name for p in (world.meta / "memory").rglob("*"))

    await svc.extract(SESSION, "closed")

    assert sorted(p.name for p in (world.meta / "memory").rglob("*")) == before


async def test_the_run_log_line_reports_the_measured_tokens(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    with caplog.at_level("INFO"):
        await svc.extract(SESSION, "closed")

    done = [r for r in caplog.records if getattr(r, "event", "") == "run.done"]
    assert done and "tokens=1234" in done[0].getMessage() and "chars_in=" in done[0].getMessage()


def test_the_model_choice() -> None:
    class Catalog:
        def __init__(self) -> None:
            self.known = {"a": ("big-model", "model-haiku-4"), "b": ("one",)}

        def first_choice(self):
            return ("a", "big-model")

        def models(self, connection: str):
            return self.known[connection]

        def get(self, connection: str):
            if connection not in self.known:
                raise KeyError(connection)

    assert (
        cheapest(("big", "x-mini", "haiku")) == "haiku" or cheapest(("big", "x-mini")) == "x-mini"
    )
    assert choose_model(Catalog(), "", "") == ("a", "model-haiku-4")
    assert choose_model(Catalog(), "b", "") == ("b", "one")
    assert choose_model(Catalog(), "a", "big-model") == ("a", "big-model")
    assert choose_model(Catalog(), "zzz", "") is None
    assert json.dumps(cheapest(())) == "null"


def test_the_cheapest_model_is_the_current_haiku_in_claudes_own_order() -> None:
    """14 ids in the order initialize returns still pick Haiku 5.5."""
    order = (
        "default",
        "opus",
        "sonnet",
        "fable",
        "haiku",
        "claude-fable-5-1",
        "claude-haiku-4-5-20251001",
        "claude-sonnet-5",
        "claude-opus-5",
        "claude-fable-5",
        "claude-opus-4-8",
        "claude-opus-4-7",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
    )

    assert cheapest(order) == "haiku"
    assert cheapest(("claude-opus-5", "claude-haiku-4-5-20251001")) == "claude-haiku-4-5-20251001"


async def test_idle_extraction_skips_sessions_without_activity_since_the_start(
    world: World,
) -> None:
    old = world.runs / "S-old.jsonl"
    write_log(old, [*turn("a", "b", "ls"), *turn("c", "d", "ls")])
    days_ago = time.time() - 3 * 86400
    os.utime(old, (days_ago, days_ago))
    svc = service(world)
    svc.request("S-old", "idle")
    await svc.wait_idle()
    assert world.starts == 0

    svc.request("S-old", "closed")  # a close still extracts
    await svc.wait_idle()
    assert world.starts == 1

    fresh = world.runs / "S-new.jsonl"
    write_log(fresh, [*turn("a", "b", "ls"), *turn("c", "d", "ls")])
    svc.request("S-new", "idle")  # activity after the start
    await svc.wait_idle()
    assert world.starts == 2


async def test_stop_candidates_are_the_grown_sessions_and_the_pending_ones(world: World) -> None:
    old = world.runs / "S-old.jsonl"
    write_log(old, [*turn("a", "b", "ls"), *turn("c", "d", "ls")])
    days_ago = time.time() - 3 * 86400
    os.utime(old, (days_ago, days_ago))
    svc = service(world)
    assert svc.stop_candidates() == []  # never extracted and not active since the start
    svc.save_pending(["S-old"])
    assert svc.stop_candidates() == ["S-old"]
    svc.save_pending([])
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"), turn("e", "f", "ls"))
    assert svc.stop_candidates() == [SESSION]
    await svc.extract(SESSION, "stop")
    assert svc.stop_candidates() == []  # the cursor is at the end
    log(world, turn("g", "h", "ls"), turn("i", "j", "ls"), turn("k", "l", "ls"), append=True)
    assert svc.stop_candidates() == [SESSION]  # grew past the cursor by a big tail
    world.config.write_text('[memory]\nextraction = "off"\n', encoding="utf-8")
    assert svc.stop_candidates() == []


async def test_a_stop_skips_a_small_tail_and_keeps_the_cursor(world: World) -> None:
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))  # two turns: under stop_min_turns
    assert svc.stop_candidates() == []
    assert svc._cursors.get(SESSION) == 0  # kept: the next extraction reads it
    log(world, turn("e", "f", "ls"), append=True)  # three turns now
    assert svc.stop_candidates() == [SESSION]
    svc.save_pending([])


async def test_a_small_pending_session_is_still_extracted_at_a_stop(world: World) -> None:
    log(world, turn("a", "b", "ls"))
    svc = service(world)
    svc.save_pending([SESSION])
    assert svc.stop_candidates() == [SESSION]


async def test_pending_sessions_are_extracted_at_start_and_a_failure_stays(world: World) -> None:
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    svc = service(world)
    svc.save_pending([SESSION])
    world.fail = True
    await svc.run_pending()
    await svc.wait_idle()
    assert svc.pending_ids() == [SESSION]  # failed: tried again next start
    world.fail = False
    svc2 = service(world)
    await svc2.run_pending()
    await svc2.wait_idle()
    assert svc2.pending_ids() == []
    assert world.starts == 2


async def test_with_the_memory_stack_every_note_is_applied(
    world: World,
) -> None:
    import subprocess

    from chassis.memory.service import MemoryStack

    for args in (("init", "-q", "-b", "main"), ("config", "user.name", "t"),
                 ("config", "user.email", "t@t")):  # fmt: skip
        subprocess.run(["git", "-C", str(world.meta), *args], check=True)
    (world.meta / "context").mkdir()
    (world.meta / "context" / "architecture.md").write_text(
        "---\nname: a\ntype: reference\ndescription: a\nupdated: 2026-11-01\n---\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(world.meta), "add", "."], check=True)
    subprocess.run(["git", "-C", str(world.meta), "commit", "-q", "-m", "init"], check=True)
    stack = MemoryStack.create(world.meta, world.root / "state" / "staging.sqlite", None)
    world.answer = json.dumps(
        {
            "observations": [
                {"type": "decision", "text": f"Free fact {TAG}", "target": None},
                {
                    "type": "change",
                    "text": f"Layout changed {TAG}",
                    "target": "context/architecture.md",
                },
            ],
            "summary": {
                k: "x" for k in ("request", "investigated", "learned", "completed", "next_steps")
            },
        }
    )
    svc = service(world, stack=stack)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    outcome = await svc.extract(SESSION, "closed")

    assert (outcome.status, outcome.notes) == ("done", 2)
    assert stack.staging.pending() == []
    assert f"- Free fact {TAG}" in (world.meta / "memory" / "_inbox" / "extraction.md").read_text(
        encoding="utf-8"
    )
    assert f"- Layout changed {TAG}" in (world.meta / "context" / "architecture.md").read_text(
        encoding="utf-8"
    )
    summary = world.meta / "history" / "sessions" / f"2026-11-13-{SESSION}.md"
    assert "2 notes queued, 2 applied" in summary.read_text(encoding="utf-8")


def test_the_extraction_runs_at_the_lowest_effort_the_model_offers() -> None:
    from chassis.sessions.constants import lowest_effort

    assert lowest_effort(["high", "low", "medium", "default"]) == "low"
    assert lowest_effort(["default"]) is None
    assert lowest_effort([]) is None
    assert lowest_effort(["fast", "slow"]) == "fast"  # unknown names: the first, as advertised


def test_the_resolved_choice_names_connection_model_and_effort() -> None:
    from types import SimpleNamespace

    from chassis.extraction.service import resolved_choice

    class Catalog:
        def first_choice(self):
            return ("a", "model-opus")

        def models(self, connection: str):
            return ("model-opus", "model-haiku-4")

        def get(self, connection: str):
            return connection

        def info(self, connection: str):
            return SimpleNamespace(efforts={"model-haiku-4": ["medium", "low"]})

    assert resolved_choice(Catalog(), "", "") == {
        "connection": "a", "model": "model-haiku-4", "effort": "low",
    }  # fmt: skip
    assert resolved_choice(Catalog(), "a", "model-opus") == {
        "connection": "a", "model": "model-opus", "effort": None,
    }  # fmt: skip


async def test_a_stop_extracts_the_turn_that_is_still_open(world: World) -> None:
    """A forced stop whose turn never settled must not lose it (it was silent)."""
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    svc = service(world)
    await svc.extract(SESSION, "stop")
    cursor = svc._cursors.get(SESSION)
    open_turn = [user("what is in the repo?"), *tool("c9", "Read x")]  # no turn_end yet
    log(world, open_turn, append=True)
    world.busy.add(SESSION)  # the engine never reports idle within the wait

    outcome = await svc.extract(SESSION, "stop")

    assert outcome.status == "done"
    assert svc._cursors.get(SESSION) > cursor


async def test_a_log_that_grew_but_has_no_complete_turn_is_unfinished_not_nothing_new(
    world: World,
) -> None:
    log(world, [user("hello"), *tool("c1", "Read x")])  # no turn_end
    world.busy.add(SESSION)
    svc = service(world)
    assert (await svc.extract(SESSION, "idle")).status == "skipped:unfinished"


async def test_one_new_turn_after_an_extraction_is_not_too_small(world: World) -> None:
    """A single turn since the cursor was skipped (min_turns), silently."""
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))
    svc = service(world)
    await svc.extract(SESSION, "stop")
    log(world, turn("read all files", "summary", "Read x"), append=True)

    outcome = await svc.extract(SESSION, "stop")

    assert outcome.status == "done" and world.starts == 2


async def test_a_stale_pending_session_without_a_complete_turn_leaves_the_list(
    world: World,
) -> None:
    log(world, [acp("usage_update", used=1, size=2)])  # the log ends with nothing to read
    svc = service(world)
    svc.save_pending([SESSION])

    await svc.run_pending()
    await svc.wait_idle()

    assert svc.pending_ids() == []
    assert world.starts == 0
    assert svc.stop_candidates() == []  # the cursor is at the end: no warning at the next stop


async def test_a_live_pending_session_without_a_complete_turn_stays_on_the_list(
    world: World,
) -> None:
    log(world, [acp("usage_update", used=1, size=2)])
    world.busy.add(SESSION)
    svc = service(world)
    svc.save_pending([SESSION])

    await svc.run_pending()
    await svc.wait_idle()

    assert svc.pending_ids() == [SESSION]


async def test_a_duplicate_of_the_sessions_own_memory_write_is_dropped_and_counted(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    import subprocess

    from chassis.memory.service import MemoryStack

    for args in (("init", "-q", "-b", "main"), ("config", "user.name", "t"),
                 ("config", "user.email", "t@t")):  # fmt: skip
        subprocess.run(["git", "-C", str(world.meta), *args], check=True)
    subprocess.run(["git", "-C", str(world.meta), "add", "."], check=True)
    subprocess.run(["git", "-C", str(world.meta), "commit", "-q", "-m", "init"], check=True)
    stack = MemoryStack.create(world.meta, world.root / "state" / "staging.sqlite", None)
    world.answer = good_answer(f"Chose ACP for all engines {TAG}", f"Port is 8765 {TAG}")
    line = f"- chose acp for all engines {TAG}"
    saved = acp("tool_call", toolCallId="m", title="mem_append", rawInput={"line": line})
    log(world, [user("decide"), saved, agent("done"), turn_end()], turn("more", "ok"))
    svc = service(world, stack=stack)

    with caplog.at_level("INFO"):
        await svc.extract(SESSION, "closed")

    done = [r for r in caplog.records if getattr(r, "event", "") == "run.done"]
    assert "duplicate=1" in done[0].getMessage() and "applied=1" in done[0].getMessage()
    inbox = (world.meta / "memory" / "_inbox" / "extraction.md").read_text(encoding="utf-8")
    assert "Port is 8765" in inbox and "Chose ACP" not in inbox
    assert stack.staging.pending() == []


async def test_the_prompt_carries_the_facts_already_in_memory(world: World) -> None:
    (world.meta / "memory" / "areas").mkdir()
    (world.meta / "memory" / "areas" / "backend.md").write_text(
        "- Item search uses ILIKE. (log:2026-11-01)\n", encoding="utf-8"
    )
    svc = service(world)
    log(world, turn("a", "b", "ls"), turn("c", "d", "ls"))

    await svc.extract(SESSION, "closed")

    prompt = world.sessions[0].sent[0]
    assert "- Item search uses ILIKE." in prompt


async def test_an_idle_request_right_after_start_is_not_lost_to_the_file_clock(
    world: World,
) -> None:
    started_at = time.time()
    just_before = world.runs / "S-just-before.jsonl"
    write_log(just_before, [*turn("a", "b", "ls"), *turn("c", "d", "ls")])
    os.utime(just_before, (started_at - 1.0, started_at - 1.0))
    svc = service(world, started_at=started_at)

    svc.request("S-just-before", "idle")
    await svc.wait_idle()

    assert world.starts == 1

    old = world.runs / "S-old.jsonl"
    write_log(old, [*turn("a", "b", "ls"), *turn("c", "d", "ls")])
    os.utime(old, (started_at - 10.0, started_at - 10.0))
    svc.request("S-old", "idle")
    await svc.wait_idle()

    assert world.starts == 1


async def test_a_linked_memory_index_is_not_read(world: World, tmp_path: Path) -> None:
    outside = tmp_path / "outside-index.md"
    outside.write_text("SECRET-INDEX-MARKER\n", encoding="utf-8")
    index = world.meta / "memory" / "MEMORY.md"
    index.unlink()
    index.symlink_to(outside)
    svc = service(world)
    log(world, turn("decide", "ok, ACP", "Read a"), turn("go on", "done", "Run b"))

    outcome = await svc.extract(SESSION, "closed")

    assert outcome.status == "done"
    prompt = world.sessions[0].sent[0]
    assert "SECRET-INDEX-MARKER" not in prompt


async def test_a_worker_session_is_never_extracted(world: World) -> None:
    log(world, turn("decide", "ok, ACP", "Read a"), turn("go on", "done", "Run b"))
    svc = service(world, is_worker=lambda _id: True)

    outcome = await svc.extract(SESSION, "closed")

    assert (outcome.status, outcome.notes) == ("off", 0)
    assert world.starts == 0
    assert svc._staging.pending() == []

    svc.save_pending([SESSION])
    assert svc.stop_candidates() == []

    await svc.run_pending()
    await svc.wait_idle()

    assert svc.pending_ids() == []
    assert world.starts == 0
