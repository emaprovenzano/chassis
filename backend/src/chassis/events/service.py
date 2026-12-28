"""The global event stream of the server: one digest per project, polled by the broker."""

from __future__ import annotations

from typing import Any

from ..memory.usermem import UserMemory
from ..projects.hub import Hub

EVENTS_INTERVAL_S = 2.0
EVENTS_POLL_S = 1.0
HEARTBEAT_S = 15.0


def snapshot(hub: Hub, user: UserMemory) -> dict[str, Any]:
    found: dict[str, Any] = {}
    pending = user.proposals.count_pending() if user.exists() else 0
    for entry in hub.registry.list():
        activity = hub.activity(entry)
        if not activity:
            found[entry.id] = {"unavailable": True}
            continue
        found[entry.id] = {
            "running": activity["running"],
            "needs_you": activity["needs_you"],
            # The UI refetches /runs only when this digest changes.
            "runs": hub.runs_version(entry),
        }
    # The UI reloads the connection lists when this changes (a background refresh found new models).
    # The UI also re-reads the update check when "updates" changes: the check starts with the
    # server, so a read at load often arrives before its first answer.
    return {
        "projects": found,
        "user_proposals": pending,
        "models": hub.catalog.models_version,
        "updates": hub.updates.version,
    }
