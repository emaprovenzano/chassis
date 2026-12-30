"""Read-side access to run metadata and event logs."""

from __future__ import annotations

import builtins
import hashlib
import json
import re
import shutil
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..connections.connection import default_context_window
from ..core import atomic
from ..core.procs import pid_alive
from ..core.timeutil import aware, epoch
from . import tail
from .insight import InsightCache
from .logline import read_line
from .redact import redact, redact_value
from .schemas import (
    ChassisEvent,
    EffectiveStatus,
    RunMeta,
    RunSummary,
    Tier,
    session_kind_of,
)
from .tail import TailState
from .tool_view import ToolViews

RUN_ID_RE = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]{1,128}$")
META_SUFFIX = ".meta.json"
JSONL_SUFFIX = ".jsonl"
TRASH_DIR = "trash"
#: Every file a run can own next to ``<run_id>.meta.json``.
RUN_FILE_SUFFIXES = (META_SUFFIX, JSONL_SUFFIX, ".prompt", ".sh", ".mcp.json", ".files")
MAX_EVENTS_LIMIT = 5000

if TYPE_CHECKING:
    from ..external import ExternalSessions

WindowResolver = Callable[[str, str], int]
#: (connection id, engine session id, cwd) -> (harness id, command to continue in its own CLI).
ResumeResolver = Callable[[str, str | None, str], tuple[str | None, str | None]]

EXTERNAL_PREFIX = "cc-"
SESSION_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")


class RunPinned(Exception):
    """The run is pinned and must be unpinned before it can be deleted."""


class RunRunning(Exception):
    """The run is still running; stop it before deleting it."""


def normalize_parent(parent: str | None) -> str | None:
    """Accept a bare Claude Code session id as parent and turn it into ``cc-<id>``."""
    if parent and SESSION_UUID_RE.fullmatch(parent):
        return f"{EXTERNAL_PREFIX}{parent}"
    return parent


class RunRegistry:
    """Enumerate and read the run files under a single ``runs`` directory."""

    def __init__(
        self,
        runs_dir: Path,
        context_window: WindowResolver | None = None,
        external: ExternalSessions | None = None,
        resume: ResumeResolver | None = None,
    ) -> None:
        self.external = external
        self.runs_dir = Path(runs_dir).expanduser().resolve()
        self._context_window = context_window
        self._resume = resume
        self._insights = InsightCache()
        # Listing runs is polled; parse a run's meta and log tail again only when the file changed.
        self._meta_cache: dict[str, tuple[tuple[int, int], RunMeta]] = {}
        self._tail_cache: dict[str, tuple[tuple[int, int], TailState]] = {}

    # -- public API -----------------------------------------------------

    def _is_external(self, run_id: str) -> bool:
        return self.external is not None and self.external.is_external(run_id)

    def list(self) -> list[RunSummary]:
        """Return every run, newest first. Unreadable metas are skipped."""
        summaries = self._list_own()
        if self.external is not None:
            summaries = self._relink_parents(summaries)
            summaries.extend(self.external.list())
            summaries.sort(key=lambda summary: epoch(summary.started_at), reverse=True)
        return summaries

    def _relink_parents(self, summaries: builtins.list[RunSummary]) -> builtins.list[RunSummary]:
        """Point children of a taken-over external session at its chassis session."""
        if self.external is None:
            return summaries
        for summary in summaries:
            if summary.parent and self.external.is_external(summary.parent):
                owner = self.external.resumed_as(summary.parent[len(EXTERNAL_PREFIX) :])
                if owner is not None:
                    summary.parent = owner
        return summaries

    def _list_own(self) -> builtins.list[RunSummary]:
        try:
            meta_files = list(self.runs_dir.glob(f"*{META_SUFFIX}"))
        except OSError:
            return []

        summaries: list[RunSummary] = []
        seen: set[str] = set()
        for meta_file in meta_files:
            run_id = meta_file.name[: -len(META_SUFFIX)]
            try:
                self._check_run_id(run_id)
                summaries.append(self._summary(self._load_meta_cached(run_id, meta_file)))
                seen.add(run_id)
            except (ValueError, OSError):
                continue
        for gone in self._meta_cache.keys() - seen:
            self._meta_cache.pop(gone, None)
            self._tail_cache.pop(gone, None)
        summaries.sort(key=lambda summary: epoch(summary.started_at), reverse=True)
        return summaries

    def runs_version(self) -> str:
        """A short digest of this project's runs, from the stat caches of ``list()``.

        It changes whenever the run list would: a meta file appears, grows or is rewritten, or a
        *live* run writes to its log (finished runs are described by their meta alone). The UI
        refetches ``/runs`` on a change instead of polling. Call ``list()`` first: the digest is
        built from the caches that listing fills.
        """
        parts: list[str] = [f"n={len(self._meta_cache)}"]
        for run_id in sorted(self._meta_cache):
            (size, mtime_ns), meta = self._meta_cache[run_id]
            parts.append(f"{run_id}:{size}:{mtime_ns}")
            if meta.status == "running":
                cached = self._tail_cache.get(run_id)
                if cached is not None:
                    (log_size, log_mtime_ns), _state = cached
                    parts.append(f"+{log_size}:{log_mtime_ns}")
        return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]  # noqa: S324 - not a secret

    def summary(self, run_id: str) -> RunSummary:
        """Return the summary for *run_id*; ``FileNotFoundError`` if unknown."""
        if self.external is not None and self._is_external(run_id):
            return self.external.summary(run_id)
        return self._summary(self._load_meta(run_id))

    def events(
        self, run_id: str, after_seq: int = -1, limit: int = 500
    ) -> builtins.list[ChassisEvent]:
        """Return events with ``seq > after_seq``, at most *limit* of them."""
        self._check_run_id(run_id)
        if self.external is not None and self._is_external(run_id):
            return self.external.events(run_id, after_seq, limit)
        limit = max(0, min(int(limit), MAX_EVENTS_LIMIT))
        path = self._jsonl_path(run_id)
        if not path.is_file():
            self._load_meta(run_id)  # raises FileNotFoundError when the run is unknown
            return []
        if limit == 0:
            return []

        events: list[ChassisEvent] = []
        views = ToolViews()
        with path.open("rb") as handle:
            for seq, raw in enumerate(handle):
                if not raw.endswith(b"\n"):
                    break
                if seq > after_seq:
                    for event in read_line(seq, raw, views):
                        events.append(_redact_event(event))
                        if len(events) >= limit:
                            return events
        return events

    def snapshot(
        self, run_id: str, count: int = 200
    ) -> tuple[builtins.list[ChassisEvent], int, int]:
        """Return ``(last count events, next line seq, byte offset)``.

        The offset always points just past the last complete line so a
        follower can read appended data without re-reading the file.
        """
        self._check_run_id(run_id)
        if self.external is not None and self._is_external(run_id):
            return self.external.snapshot(run_id, count)
        path = self._jsonl_path(run_id)
        if not path.is_file():
            return [], 0, 0

        events: deque[ChassisEvent] = deque(maxlen=max(0, count))
        seq = 0
        offset = 0
        views = ToolViews()
        with path.open("rb") as handle:
            for raw in handle:
                if not raw.endswith(b"\n"):
                    break
                offset += len(raw)
                if count > 0:
                    events.extend(_redact_event(event) for event in read_line(seq, raw, views))
                seq += 1
        return list(events), seq, offset

    def read_appended(
        self, run_id: str, offset: int, seq: int
    ) -> tuple[builtins.list[ChassisEvent], int, int]:
        """Read complete lines appended after *offset*; return new state."""
        self._check_run_id(run_id)
        if self.external is not None and self._is_external(run_id):
            return self.external.read_appended(run_id, offset, seq)
        path = self._jsonl_path(run_id)
        try:
            size = path.stat().st_size
        except OSError:
            return [], seq, offset
        if size < offset:  # truncated or rotated: skip past what we lost
            return [], seq, size
        if size == offset:
            return [], seq, offset

        with path.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(size - offset)

        last_newline = data.rfind(b"\n")
        if last_newline < 0:  # only a partial line so far
            return [], seq, offset
        complete = data[: last_newline + 1]
        events: list[ChassisEvent] = []
        for raw in complete.splitlines():
            events.extend(_redact_event(event) for event in read_line(seq, raw))
            seq += 1
        return events, seq, offset + last_newline + 1

    def update_meta(self, run_id: str, **changes: Any) -> RunSummary:
        """Merge *changes* into ``<run_id>.meta.json`` and return the new summary.

        Unknown keys written by older tools are preserved. Values must already
        be JSON-serializable (dates as ISO strings).
        """
        if self._is_external(run_id):
            raise FileNotFoundError(f"external runs are read-only: {run_id}")
        path = self._meta_path(run_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise FileNotFoundError(f"run not found: {run_id}") from None
        if not isinstance(data, dict):
            raise FileNotFoundError(f"run not found: {run_id}")
        data.update(changes)
        try:
            meta = RunMeta.model_validate(data)
        except ValueError:
            raise FileNotFoundError(f"run not found: {run_id}") from None
        tmp_path = path.with_name(f"{path.name}.tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        atomic.replace(tmp_path, path)
        return self._summary(meta)

    # -- delete, trash, pin ----------------------------------------------

    @property
    def trash_dir(self) -> Path:
        return self.runs_dir.parent / TRASH_DIR

    def delete(self, run_id: str) -> str:
        """Trash a run's files (``"trashed"``) or hide an external session (``"hidden"``).

        The memory store is never touched. Pinned and running runs are refused.
        """
        if self._is_external(run_id):
            assert self.external is not None
            self.external.hide(run_id)
            return "hidden"
        meta = self._load_meta(run_id)
        if meta.pinned:
            raise RunPinned(run_id)
        if self._effective_status(meta) == "running":
            raise RunRunning(run_id)
        dest = self.trash_dir / run_id
        dest.mkdir(parents=True, exist_ok=True)
        for suffix in RUN_FILE_SUFFIXES:
            source = self.runs_dir / f"{run_id}{suffix}"
            if source.exists():
                shutil.move(str(source), str(dest / source.name))
        return "trashed"

    def list_trash(self) -> builtins.list[dict[str, Any]]:
        """Trashed runs, most recently deleted first: id, title and deletion time."""
        items: list[dict[str, Any]] = []
        if self.trash_dir.is_dir():
            for folder in self.trash_dir.iterdir():
                meta_file = folder / f"{folder.name}{META_SUFFIX}"
                if not folder.is_dir() or not meta_file.is_file():
                    continue
                try:
                    data = json.loads(meta_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = {}
                items.append(
                    {
                        "run_id": folder.name,
                        "title": data.get("title") or data.get("task") or folder.name,
                        "kind": data.get("kind"),
                        "deleted_at": datetime.fromtimestamp(
                            folder.stat().st_mtime, UTC
                        ).isoformat(),
                    }
                )
        if self.external is not None:
            hidden_mtime = self.external.hidden_since()
            for sid, hidden_at in self.external.hidden_items():
                run_id = f"{EXTERNAL_PREFIX}{sid}"
                try:
                    title = self.external.summary(run_id).title or run_id
                except (OSError, ValueError, FileNotFoundError):
                    continue
                deleted_at = hidden_at or hidden_mtime
                if deleted_at is None:
                    continue
                items.append(
                    {
                        "run_id": run_id,
                        "title": title,
                        "kind": "external",
                        "deleted_at": deleted_at,
                    }
                )
        items.sort(key=lambda item: item["deleted_at"], reverse=True)
        return items

    def restore(self, run_id: str) -> None:
        if self._is_external(run_id):
            assert self.external is not None
            self.external.unhide(run_id)
            return
        folder = self._trash_folder(run_id)
        if not folder.is_dir():
            raise FileNotFoundError(f"not in trash: {run_id}")
        if (self.runs_dir / f"{run_id}{META_SUFFIX}").exists():
            raise FileExistsError(run_id)
        for source in folder.iterdir():
            shutil.move(str(source), str(self.runs_dir / source.name))
        folder.rmdir()

    def purge(self, run_ids: builtins.list[str]) -> int:
        """Delete the chosen runs from the trash for good; unknown ids are skipped."""
        count = 0
        forgotten: builtins.list[str] = []
        for run_id in run_ids:
            if self._is_external(run_id):
                assert self.external is not None
                sid = self.external.session_id(run_id)
                if self.external.is_hidden(sid):
                    count += 1
                    forgotten.append(sid)
                continue
            folder = self._trash_folder(run_id)
            if folder.is_dir():
                engine_sid = _engine_session_id(folder / f"{run_id}{META_SUFFIX}")
                if engine_sid is not None:
                    forgotten.append(engine_sid)
                shutil.rmtree(folder)
                count += 1
        if self.external is not None:
            self.external.forget(forgotten)
        return count

    def empty_trash(self) -> int:
        count = 0
        forgotten: builtins.list[str] = []
        if self.trash_dir.is_dir():
            for folder in self.trash_dir.iterdir():
                if folder.is_dir() and not folder.is_symlink():
                    engine_sid = _engine_session_id(folder / f"{folder.name}{META_SUFFIX}")
                    if engine_sid is not None:
                        forgotten.append(engine_sid)
                    shutil.rmtree(folder)
                    count += 1
        if self.external is not None:
            for sid, _hidden_at in self.external.hidden_items():
                forgotten.append(sid)
                count += 1
            self.external.forget(forgotten)
        return count

    def _trash_folder(self, run_id: str) -> Path:
        """The one folder of the trash a run id may name."""
        self._check_run_id(run_id)
        folder = self.trash_dir / run_id
        if folder.parent != self.trash_dir:
            raise ValueError(f"invalid run id: {run_id!r}")
        if folder.is_symlink() or (
            folder.exists() and folder.resolve().parent != self.trash_dir.resolve()
        ):
            raise ValueError(f"invalid run id: {run_id!r}")
        return folder

    def _check_run_id(self, run_id: str) -> None:
        if not RUN_ID_RE.fullmatch(run_id):
            raise ValueError(f"invalid run id: {run_id!r}")

    def meta_path(self, run_id: str) -> Path:
        return self._meta_path(run_id)

    def _meta_path(self, run_id: str) -> Path:
        self._check_run_id(run_id)
        path = (self.runs_dir / f"{run_id}{META_SUFFIX}").resolve()
        if path.parent != self.runs_dir:
            raise ValueError(f"invalid run id: {run_id!r}")
        return path

    def _jsonl_path(self, run_id: str) -> Path:
        self._check_run_id(run_id)
        path = (self.runs_dir / f"{run_id}{JSONL_SUFFIX}").resolve()
        if path.parent != self.runs_dir:
            raise ValueError(f"invalid run id: {run_id!r}")
        return path

    def _load_meta(self, run_id: str) -> RunMeta:
        path = self._meta_path(run_id)
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError):
            raise FileNotFoundError(f"run not found: {run_id}") from None
        if not isinstance(data, dict):
            raise FileNotFoundError(f"run not found: {run_id}")
        try:
            return RunMeta.model_validate(data)
        except ValueError:
            raise FileNotFoundError(f"run not found: {run_id}") from None

    def _load_meta_cached(self, run_id: str, path: Path) -> RunMeta:
        """``_load_meta`` that skips the parse while the file is unchanged."""
        try:
            stat = path.stat()
        except OSError:
            raise FileNotFoundError(f"run not found: {run_id}") from None
        sig = (stat.st_size, stat.st_mtime_ns)
        cached = self._meta_cache.get(run_id)
        if cached is not None and cached[0] == sig:
            return cached[1].model_copy(deep=True)
        meta = self._load_meta(run_id)
        self._meta_cache[run_id] = (sig, meta)
        return meta.model_copy(deep=True)

    def _tail_state_cached(self, run_id: str) -> TailState:
        try:
            stat = self._jsonl_path(run_id).stat()
        except (ValueError, OSError):
            self._tail_cache.pop(run_id, None)
            return None, None, None, None, None
        sig = (stat.st_size, stat.st_mtime_ns)
        cached = self._tail_cache.get(run_id)
        if cached is not None and cached[0] == sig:
            return cached[1]
        state = self._tail_state(run_id)
        self._tail_cache[run_id] = (sig, state)
        return state

    def _summary(self, meta: RunMeta) -> RunSummary:
        now_text, cost_usd, num_turns, tail_tokens, tail_window = self._tail_state_cached(
            meta.run_id
        )
        try:
            insight = self._insights.get(meta.run_id, self._jsonl_path(meta.run_id))
        except ValueError:
            insight = None
        resolve_window = self._context_window or _default_window
        end = meta.ended_at if meta.ended_at is not None else datetime.now(UTC)
        elapsed = max(0.0, (aware(end) - aware(meta.started_at)).total_seconds())
        fields = meta.model_dump()
        fields["parent"] = normalize_parent(meta.parent)
        if self._resume is not None:
            harness, command = self._resume(meta.connection, meta.engine_session_id, meta.cwd)
            fields["harness"] = meta.harness or harness
            fields["resume_command"] = command
        context_tokens = insight.context_tokens if insight else None
        if context_tokens is None:
            context_tokens = tail_tokens
        context_window = (insight.context_window if insight else None) or tail_window
        subagents = [s.model_copy() for s in insight.subagents.values()] if insight else None
        if subagents and meta.status in ("done", "error"):
            # The run is over, so its agent is gone: a child still marked running never reported
            # back (OpenCode sends no end event). Say it stopped, not that it is working.
            for agent in subagents:
                if agent.status == "running":
                    agent.status = "stopped"
        return RunSummary(
            **fields,
            effective_status=self._effective_status(meta),
            elapsed_s=round(elapsed, 3),
            now=redact(now_text) if now_text else None,
            cost_usd=cost_usd,
            num_turns=num_turns,
            context_tokens=context_tokens,
            context_window=context_window or resolve_window(meta.connection, meta.model),
            subagents=subagents,
            tier=_tier(meta),
            last_result_seq=insight.last_result_seq if insight else None,
            last_active_at=self.last_active(meta.run_id),
        )

    def last_active(self, run_id: str) -> datetime | None:
        """When the run's log was last written (its file mtime), or ``None`` without a log."""
        try:
            return datetime.fromtimestamp(self._jsonl_path(run_id).stat().st_mtime, UTC)
        except (ValueError, OSError):
            return None

    def _effective_status(self, meta: RunMeta) -> EffectiveStatus:
        if meta.status != "running":
            if meta.status in ("waiting_approval", "idle", "done", "error", "lost"):
                return meta.status  # type: ignore[return-value]
            return "error"
        if meta.pid is not None and not pid_alive(meta.pid):
            return "lost"
        return "running"

    def _tail_state(self, run_id: str) -> TailState:
        """Scan only the tail of the log (see :mod:`chassis.runs.tail`)."""
        return tail.scan(self._jsonl_path(run_id))


def _engine_session_id(meta_file: Path) -> str | None:
    """The agent session id of a run's meta file, else ``None``."""
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("engine_session_id")
    if not isinstance(value, str) or not value:
        value = data.get("sdk_session_id")
    return value if isinstance(value, str) and value else None


def _tier(meta: RunMeta) -> Tier:
    """Orchestrators: reasoning sessions, and a session resumed from an external one."""
    if meta.kind != "session":
        return "subshell"
    if session_kind_of(meta) == "reasoning":
        return "orchestrator"
    resumed = meta.resumed_from
    if meta.parent is None and resumed is not None and resumed.startswith(EXTERNAL_PREFIX):
        return "orchestrator"
    return "subshell"


def _default_window(_connection: str, model: str) -> int:
    return default_context_window(model)


def _redact_event(event: ChassisEvent) -> ChassisEvent:
    """Mask credentials anywhere in the ACP payloads (text, rawInput, diffs, notices)."""
    for field in ("update", "permission", "turn", "init", "tool_view"):
        value = getattr(event, field)
        if value is not None:
            setattr(event, field, redact_value(value))
    return event
