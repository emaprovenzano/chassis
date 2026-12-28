"""Read-only view of Claude Code sessions opened outside chassis.

Transcripts live in ``<claude_dir>/projects/<encoded root>/<session_id>.jsonl``.
They are exposed as runs of kind ``external`` with id ``cc-<session_id>``.
Nothing here ever writes to the Claude directory.
"""

from __future__ import annotations

import builtins
import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from ..connections.connection import default_context_window
from ..core.timeutil import epoch
from ..runs.redact import redact
from ..runs.registry import (
    EXTERNAL_PREFIX,
    JSONL_SUFFIX,
    MAX_EVENTS_LIMIT,
    META_SUFFIX,
    _redact_event,
)
from ..runs.schemas import ChassisEvent, RunMeta, RunSummary, Tier
from . import live
from .transcript import (
    FileState,
    TaskTracker,
    encode_root,
    external_run_id,
    guess_connection,
    parse_transcript_line,
    same_project,
    unit_shape,
)

RUNNING_WINDOW_S = 120.0
TITLE_MAX_CHARS = 80
WORKER_INIT_SCAN_LINES = 50
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
TITLE_KEYS = ("aiTitle", "title", "content")

WindowResolver = Callable[[str, str], int]


class ExternalSessions:
    """Discover and read external transcripts for one project root."""

    def __init__(
        self,
        root: Path,
        claude_dir: Path,
        runs_dir: Path,
        context_window: WindowResolver | None = None,
        clock: Callable[[], float] = time.time,
        hidden_file: Path | None = None,
        forgotten_file: Path | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        claude = Path(claude_dir).expanduser()
        self.transcripts_dir = claude / "projects" / encode_root(self.root)
        self.sessions_dir = claude / "sessions"
        self.runs_dir = Path(runs_dir).expanduser().resolve()
        self._context_window = context_window
        self._clock = clock
        self._hidden_file = Path(hidden_file).expanduser() if hidden_file else None
        self._forgotten_file = Path(forgotten_file).expanduser() if forgotten_file else None
        self._lock = threading.Lock()
        self._states: dict[str, FileState] = {}
        self._meta_cache: dict[str, tuple[tuple[int, int], str | None, str | None]] = {}
        self._worker_cache: dict[str, tuple[tuple[int, int], str | None]] = {}

    # -- ids ------------------------------------------------------------

    @staticmethod
    def is_external(run_id: str) -> bool:
        return run_id.startswith(EXTERNAL_PREFIX)

    @staticmethod
    def session_id(run_id: str) -> str:
        sid = run_id[len(EXTERNAL_PREFIX) :] if run_id.startswith(EXTERNAL_PREFIX) else run_id
        if not SESSION_ID_RE.fullmatch(sid):
            raise ValueError(f"invalid session id: {sid!r}")
        return sid

    def _path(self, run_id: str) -> Path:
        sid = self.session_id(run_id)
        if sid in self._forgotten():
            raise FileNotFoundError(f"run not found: {run_id}")
        path = self.transcripts_dir / f"{sid}{JSONL_SUFFIX}"
        if not path.is_file() or self._foreign(sid, path):
            raise FileNotFoundError(f"run not found: {run_id}")
        return path

    def _foreign(self, sid: str, path: Path) -> bool:
        """The transcript of another project whose path encodes to the same folder name."""
        cwd = self._state(sid, path).cwd
        return cwd is not None and not same_project(cwd, self.root)

    # -- dedup ----------------------------------------------------------

    def _owned_sessions(self) -> tuple[dict[str, str], set[str]]:
        """``(sdk session id -> chassis session run id, worker session ids)``."""
        sessions: dict[str, str] = {}
        workers: set[str] = set()
        try:
            metas = list(self.runs_dir.glob(f"*{META_SUFFIX}"))
            # A trashed run (a cancelled draft) still owns its transcript; without
            # this, chassis' own Claude Code session came back as an external "orchestrator".
            trash = self.runs_dir.parent / "trash"
            if trash.is_dir():
                metas.extend(trash.glob(f"*/*{META_SUFFIX}"))
        except OSError:
            return sessions, workers
        for meta_path in metas:
            run_id = meta_path.name[: -len(META_SUFFIX)]
            try:
                stat = meta_path.stat()
                key = (stat.st_size, stat.st_mtime_ns)
                cached = self._meta_cache.get(run_id)
                if cached is None or cached[0] != key:
                    data = json.loads(meta_path.read_text(encoding="utf-8"))
                    sdk = (
                        (data.get("engine_session_id") or data.get("sdk_session_id"))
                        if isinstance(data, dict)
                        else None
                    )
                    kind = data.get("kind") if isinstance(data, dict) else None
                    cached = (
                        key,
                        sdk if isinstance(sdk, str) and sdk else None,
                        kind if isinstance(kind, str) else None,
                    )
                    self._meta_cache[run_id] = cached
            except (OSError, ValueError):
                continue
            if cached[1] is not None:
                sessions[cached[1]] = run_id
            if cached[2] == "worker":
                worker_sid = self._worker_session_id(run_id)
                if worker_sid:
                    workers.add(worker_sid)
        return sessions, workers

    def _worker_session_id(self, run_id: str) -> str | None:
        """``session_id`` of the worker's stream-json ``system/init`` line."""
        path = self.runs_dir / f"{run_id}{JSONL_SUFFIX}"
        if not path.is_file():
            # A trashed run keeps its log in its own folder.
            path = self.runs_dir.parent / "trash" / run_id / f"{run_id}{JSONL_SUFFIX}"
        try:
            stat = path.stat()
        except OSError:
            return None
        key = (stat.st_size, stat.st_mtime_ns)
        cached = self._worker_cache.get(run_id)
        if cached is not None and cached[0] == key:
            return cached[1]
        found: str | None = None
        try:
            with path.open("rb") as handle:
                for index, raw in enumerate(handle):
                    if index >= WORKER_INIT_SCAN_LINES:
                        break
                    try:
                        payload = json.loads(raw)
                    except (ValueError, RecursionError):
                        continue
                    if (
                        isinstance(payload, dict)
                        and payload.get("type") == "system"
                        and payload.get("subtype") == "init"
                        and isinstance(payload.get("session_id"), str)
                    ):
                        found = payload["session_id"]
                        break
        except OSError:
            return None
        self._worker_cache[run_id] = (key, found)
        return found

    def resumed_as(self, session_id: str) -> str | None:
        """Run id of the chassis session that took over *session_id*, if any."""
        return self._owned_sessions()[0].get(session_id)

    # -- hidden ---------------------------------------------------------

    @staticmethod
    def _write_json(path: Path, data: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, path)

    def _hidden(self) -> dict[str, str | None]:
        if self._hidden_file is None:
            return {}
        try:
            data = json.loads(self._hidden_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if isinstance(data, list):
            return {item: None for item in data if isinstance(item, str)}
        if not isinstance(data, dict):
            return {}
        return {
            key: value if isinstance(value, str) else None
            for key, value in data.items()
            if isinstance(key, str)
        }

    def _forgotten(self) -> set[str]:
        if self._forgotten_file is None:
            return set()
        try:
            data = json.loads(self._forgotten_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        if not isinstance(data, list):
            return set()
        return {item for item in data if isinstance(item, str)}

    def hide(self, run_id: str) -> None:
        """Exclude the session from listings; the transcript is never touched."""
        if self._hidden_file is None:
            raise FileNotFoundError("hiding external sessions is not configured")
        sid = self.session_id(run_id)
        with self._lock:
            hidden = self._hidden()
            hidden[sid] = datetime.now(UTC).isoformat()
            self._write_json(self._hidden_file, hidden)

    def unhide(self, run_id: str) -> None:
        """Remove the session from the hidden map; raises when it was not hidden."""
        if self._hidden_file is None:
            raise FileNotFoundError(f"not hidden: {run_id}")
        sid = self.session_id(run_id)
        with self._lock:
            hidden = self._hidden()
            if sid not in hidden:
                raise FileNotFoundError(f"not hidden: {run_id}")
            del hidden[sid]
            self._write_json(self._hidden_file, hidden)

    def forget(self, sids: Iterable[str]) -> None:
        """Forget hidden sessions for good; their transcripts stay untouched."""
        if self._forgotten_file is None:
            return
        valid = {sid for sid in sids if isinstance(sid, str) and SESSION_ID_RE.fullmatch(sid)}
        with self._lock:
            forgotten = self._forgotten() | valid
            if self._hidden_file is not None:
                hidden = self._hidden()
                for sid in valid:
                    hidden.pop(sid, None)
                self._write_json(self._hidden_file, hidden)
            self._write_json(self._forgotten_file, sorted(forgotten))

    def hidden_since(self) -> str | None:
        """The ISO time the hidden file was last written, or ``None`` when there is none."""
        if self._hidden_file is None:
            return None
        try:
            return datetime.fromtimestamp(self._hidden_file.stat().st_mtime, UTC).isoformat()
        except OSError:
            return None

    def is_hidden(self, sid: str) -> bool:
        """Whether the external session *sid* is in the hidden map."""
        return sid in self._hidden()

    def hidden_items(self) -> list[tuple[str, str | None]]:
        """Hidden sessions that still have a transcript and are not forgotten."""
        hidden = self._hidden()
        forgotten = self._forgotten()
        return [
            (sid, hidden[sid])
            for sid in sorted(hidden)
            if sid not in forgotten
            and SESSION_ID_RE.fullmatch(sid)
            and (self.transcripts_dir / f"{sid}{JSONL_SUFFIX}").is_file()
        ]

    # -- listing --------------------------------------------------------

    def list(self) -> list[RunSummary]:
        """External sessions not owned by chassis, newest first."""
        try:
            files = [p for p in self.transcripts_dir.glob(f"*{JSONL_SUFFIX}") if p.is_file()]
        except OSError:
            return []
        sessions, workers = self._owned_sessions()
        registry = live.read_registry(self.sessions_dir)
        hidden = self._hidden()
        forgotten = self._forgotten()
        summaries: list[RunSummary] = []
        for path in files:
            sid = path.stem
            if (
                not SESSION_ID_RE.fullmatch(sid)
                or sid in sessions
                or sid in workers
                or sid in hidden
                or sid in forgotten
            ):
                continue
            try:
                if self._foreign(sid, path):
                    continue
                summaries.append(self._build(sid, path, registry, None))
            except (OSError, ValueError):
                continue
        summaries.sort(key=lambda s: epoch(s.started_at), reverse=True)
        return summaries

    def summary(self, run_id: str) -> RunSummary:
        """Summary for *run_id*; ``FileNotFoundError`` when unknown or a worker's."""
        path = self._path(run_id)
        sid = path.stem
        sessions, workers = self._owned_sessions()
        if sid in workers:
            raise FileNotFoundError(f"run not found: {run_id}")
        registry = live.read_registry(self.sessions_dir)
        return self._build(sid, path, registry, sessions.get(sid))

    def live_session(self, run_id: str) -> live.LiveSession | None:
        """Live process for the session, or ``None`` (idle or unknown)."""
        sid = self.session_id(run_id)
        registry = live.read_registry(self.sessions_dir)
        return registry.get(sid) if registry is not None else None

    def is_live(self, run_id: str) -> bool:
        """Registry-based liveness; mtime fallback when the registry is unusable."""
        sid = self.session_id(run_id)
        registry = live.read_registry(self.sessions_dir)
        if registry is not None:
            return sid in registry
        return self._recent(self.transcripts_dir / f"{sid}{JSONL_SUFFIX}")

    def can_signal(self, entry: live.LiveSession) -> bool:
        """Only processes started in the project root may be signalled."""
        if entry.cwd is None:
            return False
        try:
            return Path(entry.cwd).expanduser().resolve() == self.root
        except OSError:
            return False

    def _recent(self, path: Path) -> bool:
        return live.modified_recently(path, RUNNING_WINDOW_S, self._clock())

    def _build(
        self,
        sid: str,
        path: Path,
        registry: dict[str, live.LiveSession] | None,
        resumed_as: str | None,
    ) -> RunSummary:
        state = self._state(sid, path)
        entry = registry.get(sid) if registry is not None else None
        stat = path.stat()
        model = state.model or "unknown"
        text = state.title or state.first_user_text or sid
        title = redact(" ".join(text.split())[:TITLE_MAX_CHARS])
        started = _parse_time(state.started_at) or datetime.fromtimestamp(stat.st_mtime, UTC)
        # The registry says whether a turn is running; the file's age is only the fallback.
        busy = entry.status == "busy" if entry is not None and entry.status else None
        running = busy if busy is not None else self._recent(path)
        # A live session whose turn ended, after at least one answer, waits for the user.
        awaiting = bool(entry and entry.status and entry.status != "busy" and state.answered)
        end = datetime.now(UTC) if running else datetime.fromtimestamp(stat.st_mtime, UTC)
        elapsed = max(0.0, (end - started).total_seconds())
        connection = guess_connection(model)
        resolve_window = self._context_window or _default_window
        meta = RunMeta(
            run_id=external_run_id(sid),
            task=title,
            kind="external",
            connection=connection,
            model=model,
            cwd=str(self.root),
            status="running" if running else "idle",
            started_at=started,
            title=title,
            external_pid=entry.pid if entry else None,
            external_kind=entry.kind if entry else None,
            resumed_as=resumed_as,
        )
        return RunSummary(
            **meta.model_dump(),
            effective_status=meta.status,
            elapsed_s=round(elapsed, 3),
            now=redact(state.now) if state.now else None,
            context_tokens=state.insight.context_tokens,
            context_window=state.insight.context_window or resolve_window(connection, model),
            subagents=[s.model_copy() for s in state.insight.subagents.values()],
            tier=_external_tier(entry.kind if entry else None),
            last_result_seq=state.insight.last_result_seq,
            awaiting_reply=awaiting,
        )

    def _state(self, sid: str, path: Path) -> FileState:
        with self._lock:
            try:
                size = path.stat().st_size
            except OSError:
                self._states.pop(sid, None)
                raise
            state = self._states.setdefault(sid, FileState())
            if size < state.offset:
                state = self._states[sid] = FileState()
            if size > state.offset:
                self._advance(state, path, size)
            return state

    @staticmethod
    def _advance(state: FileState, path: Path, size: int) -> None:
        with path.open("rb") as handle:
            handle.seek(state.offset)
            data = handle.read(size - state.offset)
        end = data.rfind(b"\n")
        if end < 0:
            return
        for raw in data[: end + 1].splitlines():
            try:
                payload = json.loads(raw)
            except (ValueError, RecursionError):
                payload = None
            if isinstance(payload, dict):
                state.feed(state.lines, payload)
            state.lines += 1
        state.offset += end + 1

    # -- events ---------------------------------------------------------

    def events(
        self, run_id: str, after_seq: int = -1, limit: int = 500
    ) -> builtins.list[ChassisEvent]:
        path = self._path(run_id)
        limit = max(0, min(int(limit), MAX_EVENTS_LIMIT))
        if limit == 0:
            return []
        tracker = TaskTracker()
        events: list[ChassisEvent] = []
        with path.open("rb") as handle:
            for seq, raw in enumerate(handle):
                if not raw.endswith(b"\n"):
                    break
                for event in parse_transcript_line(seq, raw, tracker, emit=seq > after_seq):
                    events.append(_redact_event(event))
                    if len(events) >= limit:
                        return events
        return events

    def snapshot(
        self, run_id: str, count: int = 200
    ) -> tuple[builtins.list[ChassisEvent], int, int]:
        path = self._path(run_id)
        events: deque[ChassisEvent] = deque(maxlen=max(0, count))
        tracker = TaskTracker()
        seq = 0
        offset = 0
        with path.open("rb") as handle:
            for raw in handle:
                if not raw.endswith(b"\n"):
                    break
                offset += len(raw)
                events.extend(
                    _redact_event(e)
                    for e in parse_transcript_line(seq, raw, tracker, emit=count > 0)
                )
                seq += 1
        return list(events), seq, offset

    def read_appended(
        self, run_id: str, offset: int, seq: int
    ) -> tuple[builtins.list[ChassisEvent], int, int]:
        try:
            path = self._path(run_id)
            size = path.stat().st_size
        except (OSError, FileNotFoundError):
            return [], seq, offset
        if size < offset:
            return [], seq, size
        if size == offset:
            return [], seq, offset
        with path.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(size - offset)
        last_newline = data.rfind(b"\n")
        if last_newline < 0:
            return [], seq, offset
        complete = data[: last_newline + 1]
        lines = complete.splitlines()
        has_sidechain = b"isSidechain" in complete
        tracker = self._tracker_at(path, offset) if has_sidechain else TaskTracker()
        events: list[ChassisEvent] = []
        for raw in lines:
            events.extend(
                _redact_event(e) for e in parse_transcript_line(seq, raw, tracker, emit=True)
            )
            seq += 1
        return events, seq, offset + last_newline + 1

    # -- history --------------------------------------------------------

    def line_count(self, run_id: str) -> int:
        """Number of complete lines in the transcript right now."""
        data = self._path(run_id).read_bytes()
        return data.count(b"\n")

    def history(
        self,
        run_id: str,
        *,
        lines: int | None,
        before: int | None,
        messages: int,
    ) -> tuple[builtins.list[ChassisEvent], int | None, int]:
        """A page of whole messages from the first *lines* lines of a transcript.

        Returns ``(events, next_cursor, total_messages)``. The cursor is a message
        index: the page is the *messages* messages preceding message *before*
        (default: the end). Event ``seq`` values are negative: ``-1`` is the last
        line of the frozen slice, so they never collide with the follower's own
        events and do not change between pages.
        """
        path = self._path(run_id)
        tracker = TaskTracker()
        units: list[list[ChassisEvent]] = []
        last_message_id: str | None = None
        count = 0
        with path.open("rb") as handle:
            for raw in handle:
                if not raw.endswith(b"\n") or (lines is not None and count >= lines):
                    break
                events = parse_transcript_line(count, raw, tracker, emit=True)
                count += 1
                kind, message_id, attaches = unit_shape(raw)
                if kind is None:
                    continue
                if units and (attaches or (message_id and message_id == last_message_id)):
                    units[-1].extend(events)
                else:
                    units.append(list(events))
                last_message_id = message_id if kind == "assistant" else None
        units = [unit for unit in units if unit]
        total = len(units)
        end = total if before is None else max(0, min(before, total))
        start = max(0, end - max(1, messages))
        page: list[ChassisEvent] = []
        for unit in units[start:end]:
            for event in unit:
                event.seq = event.seq - count
                page.append(_redact_event(event))
        return page, (start if start > 0 else None), total

    @staticmethod
    def _tracker_at(path: Path, offset: int) -> TaskTracker:
        """Rebuild the open-Task state from the file prefix before *offset*."""
        tracker = TaskTracker()
        with path.open("rb") as handle:
            data = handle.read(offset)
        for raw in data.splitlines():
            parse_transcript_line(0, raw, tracker, emit=False)
        return tracker


def _external_tier(kind: str | None) -> Tier:
    """Interactive (or not currently running) external sessions are orchestrators."""
    return "orchestrator" if kind in (None, "interactive") else "subshell"


def _default_window(_connection: str, model: str) -> int:
    return default_context_window(model)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
