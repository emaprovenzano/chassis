"""What chassis started, and how to close it: the runs of each project.

The list is built from the run registry of each project; nothing here changes
``sessions/manager.py``. An SDK session is closed by the server that owns it (never by killing
the server's children); a run whose process is gone is only marked done.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..core.auth import cli_session
from ..core.security import cookie_name
from ..runs.registry import JSONL_SUFFIX, RunRegistry
from ..runs.schemas import RunSummary

#: A run still marked running, with no write to its meta or log for this long, is `stale`.
STALE_AFTER_S = 10 * 60
FINISHED_STATUSES = frozenset({"done", "error"})
#: States a cleanup command acts on (`chassis sessions close --stale`).
CLEANUP_STATES = ("stale", "orphan")
HTTP_TIMEOUT_S = 10.0
#: The CLI's own request to the server: a proxy on this machine must never see the login cookie.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
#: Needs the user first: shown before the calm states.
STATE_ORDER = ("stale", "orphan", "waiting", "running", "idle", "finished")


@dataclass
class Row:
    """One session chassis knows about: a run."""

    id: str
    kind: str
    state: str
    age_s: float
    project: str | None = None
    project_id: str | None = None
    last_activity: float | None = None
    detail: str = ""
    run_id: str | None = None
    pid: int | None = None
    registry: RunRegistry | None = None
    run: RunSummary | None = None
    #: Set to ``process`` on an orphan run: it is marked running but its process is gone.
    gone: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project": self.project,
            "kind": self.kind,
            "state": self.state,
            "age_s": round(self.age_s, 3),
            "last_activity": _iso(self.last_activity),
            "detail": self.detail,
            "pid": self.pid,
            "gone": self.gone,
        }


@dataclass
class CloseResult:
    """What happened to one row."""

    id: str
    state: str
    action: str  # closed | marked | skipped | failed
    ok: bool = True
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state,
            "action": self.action,
            "ok": self.ok,
            "reason": self.reason,
        }


# -- reading ----------------------------------------------------------------


def _iso(moment: float | None) -> str | None:
    return None if moment is None else datetime.fromtimestamp(moment, UTC).isoformat()


def _last_write(registry: RunRegistry, run_id: str) -> float | None:
    """The newest mtime of the run's meta and log, or None when both are gone."""
    stamps: list[float] = []
    for path in (registry.meta_path(run_id), registry.runs_dir / f"{run_id}{JSONL_SUFFIX}"):
        try:
            stamps.append(path.stat().st_mtime)
        except OSError:
            continue
    return max(stamps) if stamps else None


def _age(run: RunSummary, now: float) -> float:
    """How long ago the run ended (or started, if it is still going): the AGE column.

    It used to be the run's *duration* (ended minus started), which read as "56s" for a run whose
    last activity was five days ago. Age answers "how old is this", like the LAST column.
    """
    reference = run.ended_at if run.ended_at is not None else run.started_at
    try:
        moment = reference.timestamp()
    except (AttributeError, ValueError):
        return 0.0
    return max(0.0, now - moment)


def _row_state(run: RunSummary, now: float, last_write: float | None) -> str:
    status = run.effective_status
    if status == "lost":
        return "orphan"  # marked running, but its process is gone
    if status in FINISHED_STATUSES:
        return "finished"
    if status == "waiting_approval" or run.awaiting_reply:
        return "waiting"
    if status != "running" and run.question is not None:
        return "waiting"
    if status == "idle":
        return "idle"
    if last_write is not None and now - last_write >= STALE_AFTER_S:
        return "stale"
    return "running"


def collect(
    projects: list[tuple[str, str, RunRegistry]],
    *,
    now: float | None = None,
) -> list[Row]:
    """Runs of *projects* (``(name, id, registry)``)."""
    moment = time.time() if now is None else now
    rows: list[Row] = []
    for name, project_id, registry in projects:
        try:
            runs = registry.list()
        except OSError:
            runs = []
        for run in runs:
            detail = f"pid {run.pid}" if run.pid else ""
            last_write = None if run.kind == "external" else _last_write(registry, run.run_id)
            state = _row_state(run, moment, last_write)
            gone = "process" if state == "orphan" and run.kind != "external" else None
            rows.append(
                Row(
                    id=run.run_id,
                    kind=run.kind,
                    state=state,
                    age_s=_age(run, moment),
                    project=name,
                    project_id=project_id,
                    last_activity=max(
                        [s for s in (last_write, _stamp(run.ended_at)) if s is not None],
                        default=None,
                    ),
                    detail=detail,
                    run_id=run.run_id,
                    pid=run.pid,
                    registry=registry,
                    run=run,
                    gone=gone,
                )
            )
    rows.sort(key=lambda row: (STATE_ORDER.index(row.state), -row.age_s))
    return rows


def _stamp(value: datetime | None) -> float | None:
    try:
        return None if value is None else value.timestamp()
    except (AttributeError, ValueError):
        return None


def cleanup_note(rows: list[Row]) -> str | None:
    """What ``sessions close --stale`` would act on, worded for ``status`` and ``sessions``."""
    stale = sum(1 for row in rows if row.state == "stale")
    gone_process = sum(1 for row in rows if row.gone == "process")
    parts = []
    if stale:
        parts.append(f"{stale} stale")
    if gone_process:
        parts.append(f"{gone_process} orphan run{'s' if gone_process > 1 else ''} (process gone)")
    return ", ".join(parts) or None


def cleanup(rows: list[Row]) -> list[Row]:
    """The rows a cleanup command acts on: stale and orphan."""
    return [row for row in rows if row.state in CLEANUP_STATES]


def counts(rows: list[Row]) -> dict[str, int]:
    found: dict[str, int] = {}
    for row in rows:
        found[row.state] = found.get(row.state, 0) + 1
    return found


# -- closing ----------------------------------------------------------------


def _stop_over_http(port: int, project_id: str, run_id: str, state_dir: Path) -> tuple[bool, str]:
    """Ask the running server to close its SDK session (it owns the child process).

    The login cookie is a CLI session for this one request only, revoked on the way out: a close
    must never leave one more valid browser session behind in ``sessions.json``.
    """
    url = f"http://127.0.0.1:{port}/api/p/{project_id}/runs/{run_id}/stop"
    try:
        with cli_session(state_dir) as secret:
            request = urllib.request.Request(  # noqa: S310 - fixed localhost URL
                url,
                method="POST",
                headers={"Cookie": f"{cookie_name(port)}={secret}"},
            )
            with _DIRECT.open(request, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310
                return 200 <= response.status < 300, f"http {response.status}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        return False, f"http {exc.code}: {detail.strip()}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return False, f"the server did not answer: {exc}"


def _mark_done(row: Row) -> bool:
    if row.registry is None or row.run_id is None:
        return False
    try:
        row.registry.update_meta(
            row.run_id,
            status="done",
            ended_at=datetime.now(UTC).isoformat(),
            stopped=True,
            live=False,
        )
    except (OSError, ValueError):
        return False
    return True


def _close_run_row(row: Row, *, port: int | None, state_dir: Path) -> CloseResult:
    run = row.run
    if row.kind == "external":
        return CloseResult(
            row.id, row.state, "skipped", ok=False, reason="external sessions are read-only"
        )
    if row.kind == "session" and run is not None and run.pid:
        if port is None:
            return CloseResult(
                row.id,
                row.state,
                "skipped",
                ok=False,
                reason="the server is not running: start it with `chassis start` and retry",
            )
        if row.project_id is None:
            return CloseResult(
                row.id, row.state, "skipped", ok=False, reason="the project is unknown"
            )
        ok, detail = _stop_over_http(port, row.project_id, row.run_id or row.id, state_dir)
        return CloseResult(
            row.id,
            row.state,
            "closed" if ok else "failed",
            ok=ok,
            reason=None if ok else detail,
        )
    if row.state == "finished":
        return CloseResult(row.id, row.state, "skipped", reason="already finished")
    marked = _mark_done(row)
    return CloseResult(
        row.id,
        row.state,
        "marked" if marked else "failed",
        ok=marked,
        reason=None if marked else "could not write the run meta",
    )


def close(
    rows: list[Row], *, port: int | None = None, state_dir: Path | None = None
) -> list[CloseResult]:
    """Close *rows*: an SDK session through its server, any other run by marking it done."""
    if state_dir is None:
        raise ValueError("state_dir is required to close SDK sessions")
    return [_close_run_row(row, port=port, state_dir=state_dir) for row in rows]
