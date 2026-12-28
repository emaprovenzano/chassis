"""When an extraction runs, on what, and what it needs: one at a time per project.

A session is extracted when it ends (a worker's report, an idle stop, a close by the user) and,
for an orchestrator that stays open, after it sat idle. Each run reads only what the session logged
since the last one (the cursor). The model is asked in a headless engine session of the connection
chosen in Settings; its answer is validated as a whole and goes to the staging queue and a local
summary file. Nothing here writes the memory itself.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core import atomic, logs, tomlfile, userdirs
from ..core.pathutil import PathError, confine
from ..engines.base import EngineSession
from ..memory import review
from ..memory.errors import StoreError
from ..memory.index import INDEX
from ..memory.repository import MemoryStore
from ..memory.service import MemoryStack
from ..memory.staging import StagingQueue
from ..sessions.constants import lowest_effort
from . import transcript
from .cursors import Cursors
from .output import queue_observations, write_summary
from .parse import InvalidExtraction, parse
from .prompt import build, facts
from .runner import ExtractionFailed, ask

log = logs.get("extraction")

#: A turn that is still running is waited for this many times ``settle_s`` before the run reads
#: what is complete.
SETTLE_TRIES = 60
#: After a failed run the session is not tried again for this long.
RETRY_AFTER_S = 600.0
RUN_TIMEOUT_S = 300.0
#: File times use the kernel's coarse clock and can be a little behind ``time.time()``.
MTIME_SLACK_S = 2.0
#: Sessions a stop could not extract (in time, or at all), per project: extracted at next start.
PENDING_FILE = "extraction-pending.json"
#: Outcomes that settle a session: anything else (failed, invalid, unfinished, no connection)
#: keeps it on the pending list for the next start.
SETTLED = ("done", "off", "skipped:too small", "skipped:nothing new")
MAX_ROUNDS = 3
#: Reasons that end a session's work: its complete turns are extracted whatever their size.
ENDS = ("closed", "stop", "start")
#: Model names that say "small and cheap"; the first one that matches wins.
CHEAP_HINTS = ("haiku", "mini", "flash", "lite", "small", "nano")

OpenEngine = Callable[[str, str, Path], Awaitable[EngineSession]]
IsBusy = Callable[[str], bool]
#: Whether a session is a worker: its lead records what it learned, so nothing is extracted.
IsWorker = Callable[[str], bool]
Choose = Callable[[str, str], tuple[str, str] | None]


def cheapest(models: tuple[str, ...]) -> str | None:
    for hint in CHEAP_HINTS:
        for model in models:
            if hint in model.lower():
                return model
    return models[0] if models else None


def resolved_choice(catalog: Any, connection: str, model: str) -> dict[str, str | None] | None:
    """What the extraction really runs on, for Settings: the connection, model and effort."""
    chosen = choose_model(catalog, connection, model)
    if chosen is None:
        return None
    found, picked = chosen
    try:
        levels = catalog.info(catalog.get(found)).efforts.get(picked, [])
    except Exception:  # no effort facts: the model runs at its own default
        levels = []
    return {"connection": found, "model": picked, "effort": lowest_effort(levels)}


def choose_model(catalog: Any, connection: str, model: str) -> tuple[str, str] | None:
    """The connection and model to extract on: the configured ones, else the cheapest model of
    the first connection that works. ``None`` when there is none."""
    if not connection:
        first = catalog.first_choice()
        if first is None:
            return None
        connection = first[0]
    try:
        models = catalog.models(connection)
        catalog.get(connection)
    except Exception:  # an unknown connection: nothing to extract on
        return None
    picked = model if model and (not models or model in models) else cheapest(models)
    return (connection, picked) if picked else None


@dataclass(frozen=True)
class Outcome:
    """What one call of :meth:`ExtractionService.extract` did (``done`` or why it did not)."""

    status: str
    notes: int = 0


class ExtractionService:
    """The extractions of one project."""

    def __init__(
        self,
        *,
        runs_dir: Path,
        state_dir: Path,
        meta_dir: Path,
        staging: StagingQueue,
        store: MemoryStore,
        config_file: Path,
        choose: Choose,
        open_engine: OpenEngine,
        is_busy: IsBusy = lambda _id: False,
        is_worker: IsWorker = lambda _id: False,
        settle_s: float = 1.0,
        timeout_s: float = RUN_TIMEOUT_S,
        now: Callable[[], datetime] = datetime.now,
        clock: Callable[[], float] | None = None,
        started_at: float | None = None,
        stack: MemoryStack | None = None,
    ) -> None:
        self._runs_dir = Path(runs_dir)
        self._state_dir = Path(state_dir)
        self._work_dir = self._state_dir / "extraction"
        self._meta_dir = Path(meta_dir)
        self._staging = staging
        self._store = store
        self._config_file = Path(config_file)
        #: With the memory stack, an extraction applies the notes that need no one.
        self._stack = stack
        self._choose = choose
        self._open_engine = open_engine
        self._is_busy = is_busy
        self._is_worker = is_worker
        self._settle_s = settle_s
        self._timeout_s = timeout_s
        self._now = now
        self._clock = clock or time.monotonic
        #: Wall time of the server start: an idle scan leaves alone the sessions with no activity
        #: since (no backfill of old sessions at the first start); a close still extracts.
        self._started_at = time.time() if started_at is None else started_at
        self._cursors = Cursors(Path(state_dir) / "extraction.json")
        self._queue: deque[tuple[str, str]] = deque()
        self._queued: set[str] = set()
        self._worker: asyncio.Task[None] | None = None
        self._pending_task: asyncio.Task[None] | None = None
        #: One run at a time per project.
        self._lock = asyncio.Lock()
        self._retry_at: dict[str, float] = {}
        #: Session -> cursor of the last invalid answer (bug 8).
        self._invalid_at: dict[str, int] = {}
        #: Size of each run log when it was last found to have nothing to extract: an idle scan
        #: does not read it again until it grows.
        self._seen_size: dict[str, int] = {}

    # -- settings -------------------------------------------------------

    def settings(self) -> dict[str, Any]:
        return userdirs.extraction_settings(tomlfile.read(self._config_file))

    def idle_seconds(self) -> float | None:
        """How long an open orchestrator sits idle before it is extracted; ``None`` when off."""
        found = self.settings()
        return found["idle_minutes"] * 60.0 if found["enabled"] else None

    # -- requests -------------------------------------------------------

    def request(self, session_id: str, reason: str) -> None:
        """Ask for an extraction of *session_id*; it runs in the background, in turn."""
        if session_id in self._queued or self._clock() < self._retry_at.get(session_id, 0.0):
            return
        if not self._worth_a_look(session_id):
            return
        if reason == "idle" and not self._active_since_start(session_id):
            return
        self._queued.add(session_id)
        self._queue.append((session_id, reason))
        if self._worker is None or self._worker.done():
            self._worker = asyncio.get_running_loop().create_task(
                self._drain(), name="chassis-extraction"
            )

    def _active_since_start(self, session_id: str) -> bool:
        try:
            return (
                self._runs_dir / f"{session_id}.jsonl"
            ).stat().st_mtime >= self._started_at - MTIME_SLACK_S
        except OSError:
            return False

    def _worth_a_look(self, session_id: str) -> bool:
        """A lead's log that grew since it was last found empty-handed (cheap: a file size)."""
        if self._is_worker(session_id):
            return False
        try:
            size = (self._runs_dir / f"{session_id}.jsonl").stat().st_size
        except OSError:
            return False
        return size != self._seen_size.get(session_id)

    async def _drain(self) -> None:
        while self._queue:
            session_id, reason = self._queue.popleft()
            try:
                await self.extract(session_id, reason)
            except Exception:  # one session's failure must not stop the others
                log.exception("extraction of %s failed", session_id)
            finally:
                self._queued.discard(session_id)

    async def wait_idle(self) -> None:
        """Until the queue is empty (tests)."""
        while True:
            running = {t for t in (self._worker, self._pending_task) if t and not t.done()}
            if not running:
                return
            await asyncio.wait(running)

    # -- stop and start -----------------------------------------

    def pending_ids(self) -> list[str]:
        """The sessions a stop left unextracted."""
        try:
            data = json.loads((self._state_dir / PENDING_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        found = data.get("sessions") if isinstance(data, dict) else None
        return [s for s in found if isinstance(s, str)] if isinstance(found, list) else []

    def save_pending(self, session_ids: list[str]) -> None:
        path = self._state_dir / PENDING_FILE
        if not session_ids:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp")
        tmp.write_text(json.dumps({"sessions": session_ids}), encoding="utf-8")
        atomic.replace(tmp, path)

    def stop_candidates(self) -> list[str]:
        """The sessions to extract at a stop: the pending ones and those whose log grew past the
        cursor. A session never extracted counts only if it was active since the server start
        (the old ones are not backfilled). The idle rule does not apply; ``_worth_a_look`` does.
        A tail of fewer than ``stop_min_turns`` complete turns is left for the next extraction
        (the cursor stays); a pending session is extracted whatever its size."""
        settings = self.settings()
        if not settings["enabled"]:
            return []
        pending = self.pending_ids()
        found = list(pending)
        for path in sorted(self._runs_dir.glob("*.jsonl")):
            if path.stem not in found and self._grew(path):
                found.append(path.stem)
        return [
            s
            for s in found
            if self._worth_a_look(s)
            and (s in pending or self._big_tail(s, settings["stop_min_turns"]))
        ]

    def _big_tail(self, session_id: str, minimum: int) -> bool:
        """Whether the work since the cursor has *minimum* complete turns; a skip is logged."""
        excerpt = transcript.read(
            self._runs_dir / f"{session_id}.jsonl",
            session_id,
            self._cursors.get(session_id),
            final=True,
        )
        if excerpt.turns >= minimum:
            return True
        logs.event(
            "extraction",
            "run.skipped",
            level=logging.INFO,
            session=session_id,
            turns=excerpt.turns,
            reason=f"stop: tail under {minimum} turns, kept for the next extraction",
        )
        return False

    def _grew(self, path: Path) -> bool:
        cursor = self._cursors.get(path.stem)
        try:
            with path.open("rb") as handle:
                lines = sum(1 for _ in handle)
            if cursor:
                return lines > cursor
            return lines > 0 and path.stat().st_mtime >= self._started_at - MTIME_SLACK_S
        except OSError:
            return False

    async def run_pending(self) -> None:
        """At server start: extract what the last stop left, in the background, before the rest."""
        ids = self.pending_ids()
        if not ids:
            return

        async def go() -> None:
            for session_id in ids:
                try:
                    outcome = await self.extract(session_id, "start")
                except Exception:  # one session's failure must not stop the others
                    log.exception("extraction of %s failed", session_id)
                    continue
                logs.event(
                    "extraction",
                    "pending.extract",
                    level=logging.INFO,
                    session=session_id,
                    outcome=outcome.status,
                )
                if outcome.status in SETTLED:
                    self.save_pending([s for s in self.pending_ids() if s != session_id])

        self._pending_task = asyncio.get_running_loop().create_task(go(), name="chassis-pending")

    # -- one extraction -------------------------------------------------

    async def extract(self, session_id: str, reason: str) -> Outcome:
        """Extract what *session_id* did since its cursor; one run at a time."""
        async with self._lock:
            return await self._extract(session_id, reason)

    async def _settled(self, session_id: str) -> bool:
        for _ in range(SETTLE_TRIES):
            if not self._is_busy(session_id):
                return True
            await asyncio.sleep(self._settle_s)
        return False

    async def _extract(self, session_id: str, reason: str) -> Outcome:
        settings = self.settings()
        if not settings["enabled"] or self._is_worker(session_id):
            return Outcome("off")
        # A stop or a start ends the session's work: a turn still open is read as it is.
        final = reason in ("stop", "start") or await self._settled(session_id)
        notes = 0
        outcome = Outcome("skipped:nothing new")
        for round_number in range(MAX_ROUNDS):
            cursor = self._cursors.get(session_id)
            excerpt = transcript.read(
                self._runs_dir / f"{session_id}.jsonl", session_id, cursor, final=final
            )
            if excerpt.turns == 0:
                self._note_size(session_id)
                lines = self._line_count(session_id)
                if round_number == 0 and cursor < lines:
                    live = self._is_busy(session_id)
                    logs.event(
                        "extraction",
                        "run.skipped",
                        level=logging.INFO,
                        session=session_id,
                        reason="nothing complete since the cursor"
                        + ("" if live else ", session not live: settled"),
                    )
                    if live:
                        return Outcome("skipped:unfinished")
                    # No turn will ever complete in a session that is not running: the lines are
                    # left behind, so the session leaves the pending list (and this is logged once).
                    self._cursors.set(session_id, lines)
                    return Outcome("skipped:nothing new")
                break
            # An idle scan judges a session by its size: a first extraction needs ``min_turns`` and
            # every one needs a tool call. A close or a stop takes any complete turn (a decision
            # can be pure chat). What a later run reads is the work since the last, maybe one turn.
            if (
                round_number == 0
                and reason not in ENDS
                and (
                    (cursor == 0 and excerpt.turns < settings["min_turns"])
                    or excerpt.tool_calls == 0
                )
            ):
                logs.event(
                    "extraction",
                    "run.skipped",
                    level=logging.INFO,
                    session=session_id,
                    turns=excerpt.turns,
                    tool_calls=excerpt.tool_calls,
                    reason=reason,
                )
                self._note_size(session_id)
                return Outcome("skipped:too small")
            chosen = self._choose(settings["connection"], settings["model"])
            if chosen is None:
                logs.event(
                    "extraction",
                    "run.skipped",
                    level=logging.WARNING,
                    session=session_id,
                    reason="no connection or model to extract on",
                )
                return Outcome("skipped:no connection")
            try:
                done = await self._run(session_id, reason, chosen, excerpt)
            except ExtractionFailed as exc:
                logs.event(
                    "extraction",
                    "run.failed",
                    level=logging.WARNING,
                    session=session_id,
                    error=str(exc)[:300],
                )
                self._retry_at[session_id] = self._clock() + RETRY_AFTER_S
                return Outcome("failed", notes)
            if done.status == "done":
                self._cursors.set(session_id, excerpt.end)
                self._invalid_at.pop(session_id, None)
                self._retry_at.pop(session_id, None)
                notes += done.notes
                outcome = Outcome("done", notes)
            elif done.status == "invalid":
                cursor = self._cursors.get(session_id)
                if self._invalid_at.get(session_id) == cursor:
                    self._cursors.set(session_id, excerpt.end)
                    self._invalid_at.pop(session_id, None)
                    logs.event(
                        "extraction",
                        "run.dropped",
                        level=logging.WARNING,
                        session=session_id,
                        reason="invalid twice",
                    )
                else:
                    self._invalid_at[session_id] = cursor
                    self._retry_at[session_id] = self._clock() + RETRY_AFTER_S
                return Outcome("invalid", notes)
            else:
                outcome = Outcome(done.status, notes)
            if not excerpt.more:
                break
        return outcome

    def _line_count(self, session_id: str) -> int:
        try:
            with (self._runs_dir / f"{session_id}.jsonl").open("rb") as handle:
                return sum(1 for _ in handle)
        except OSError:
            return 0

    def _note_size(self, session_id: str) -> None:
        with contextlib.suppress(OSError):
            self._seen_size[session_id] = (self._runs_dir / f"{session_id}.jsonl").stat().st_size

    async def _run(
        self,
        session_id: str,
        reason: str,
        chosen: tuple[str, str],
        excerpt: transcript.Excerpt,
    ) -> Outcome:
        connection, model = chosen
        index = self._index_text()
        entries = [
            {k: str(e.get(k, "")) for k in ("path", "name", "description")}
            for e in self._store.list()
            if e["path"] != INDEX
        ]
        known = facts([(e["path"], self._body(e["path"])) for e in entries])
        prompt = build(index, entries, known, excerpt.text, f"{self._now():%Y-%m-%d}")
        self._work_dir.mkdir(parents=True, exist_ok=True)
        try:
            engine = await self._open_engine(connection, model, self._work_dir)
        except Exception as exc:  # the connection cannot start: same as a failed run
            raise ExtractionFailed(str(exc) or exc.__class__.__name__) from exc
        answer = await ask(engine, prompt, self._timeout_s)
        try:
            extraction = parse(answer.text)
        except InvalidExtraction as exc:
            logs.event(
                "extraction",
                "run.invalid",
                level=logging.WARNING,
                session=session_id,
                error=str(exc),
                chars_out=len(answer.text),
            )
            return Outcome("invalid")
        for reason in extraction.dropped:
            logs.event(
                "extraction",
                "observation.dropped",
                level=logging.WARNING,
                session=session_id,
                reason=reason,
            )
        queued = queue_observations(self._staging, session_id, extraction)
        applied, duplicates = self._apply(session_id, queued, connection, excerpt.written)
        write_summary(self._meta_dir, session_id, extraction, self._now(), len(queued), applied)
        logs.event(
            "extraction",
            "run.done",
            level=logging.INFO,
            session=session_id,
            reason=reason,
            connection=connection,
            model=model,
            turns=excerpt.turns,
            chars_in=len(prompt),
            chars_out=len(answer.text),
            tokens=answer.tokens,
            cost_usd=answer.cost_usd,
            observations=len(extraction.observations),
            dropped=len(extraction.dropped),
            queued=len(queued),
            applied=applied,
            duplicate=duplicates,
        )
        return Outcome("done", len(queued))

    def _apply(
        self, session_id: str, note_ids: list[int], connection: str, written: tuple[str, ...]
    ) -> tuple[int, int]:
        """The notes that need no one are written now; the rest stay in the queue.
        Returns how many were applied and how many dropped as duplicates."""
        if self._stack is None or not note_ids:
            return 0, 0
        try:
            found = review.apply_extraction(self._stack, session_id, note_ids, connection, written)
        except Exception:  # noqa: BLE001 - the notes stay queued, as before
            log.exception("auto-apply of %s failed", session_id)
            return 0, 0
        return len(found["applied"]), len(found["duplicates"])

    def _body(self, path: str) -> str:
        try:
            return str(self._store.read(path)["body"])
        except StoreError:
            return ""

    def _index_text(self) -> str:
        try:
            path = confine(self._meta_dir, f"memory/{INDEX}")
            return path.read_text(encoding="utf-8", errors="replace")
        except (OSError, PathError):
            return ""
