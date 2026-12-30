"""What a run list says about a project: running sessions, "your turn", last activity.

Mirrors the frontend's session status (``displayStatus``, ``isRunActive``, ``needsYou``).
"""

from __future__ import annotations

from typing import Any


def display_status(run: Any) -> str:
    if run.status == "waiting_approval":
        return "waiting"
    if run.status == "idle":
        return "idle"
    if run.effective_status == "running":
        return "running"
    if run.effective_status == "waiting_approval":
        return "waiting"
    return str(run.effective_status)


def is_active(run: Any) -> bool:
    if run.kind == "external":
        return (
            display_status(run) == "running"
            or run.status == "running"
            or getattr(run, "external_pid", None) is not None
        )
    if run.kind == "session" and run.status == "idle" and getattr(run, "live", None) is False:
        return False
    return display_status(run) in ("running", "waiting", "idle")


def is_orchestrator(run: Any) -> bool:
    return bool(run.tier == "orchestrator")


def needs_you(run: Any) -> bool:
    status = display_status(run)
    if status == "waiting" or bool(getattr(run, "awaiting_reply", False)):
        return True
    return bool(getattr(run, "question", None)) and status != "running"


def project_activity(runs: list[Any]) -> dict[str, Any]:
    """Counts for the project cards, the switcher badges and the tab title."""
    open_orchestrators = [r for r in runs if is_orchestrator(r) and is_active(r)]
    stamps = [s for r in runs for s in (r.ended_at, r.started_at) if s]
    return {
        "running": sum(1 for r in runs if is_active(r) and display_status(r) == "running"),
        "open": len(open_orchestrators),
        "needs_you": sum(1 for r in open_orchestrators if needs_you(r)),
        "last_activity": max(stamps).isoformat() if stamps else None,
    }
