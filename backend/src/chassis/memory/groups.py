"""Memory file groups (framework-neutral)."""

from __future__ import annotations

ROOT_GROUPS = {
    "profile.md": "profile",
    "preferences.md": "preferences",
    "project.md": "project",
    "MEMORY.md": "index",
    "todo.md": "todo",
}
DIR_GROUPS = {
    "topics": "topics",
    "areas": "areas",
    "people": "people",
    "_inbox": "inbox",
    "inbox": "inbox",
    "context": "context",
}


def group_of(rel: str) -> str | None:
    parts = rel.split("/")
    if len(parts) == 1:
        return ROOT_GROUPS.get(parts[0])
    return DIR_GROUPS.get(parts[0])
