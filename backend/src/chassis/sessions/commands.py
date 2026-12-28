"""The agent's own slash commands, as ACP advertises them.

An agent sends ``available_commands_update`` with ``availableCommands: [{name, description,
input: {hint}}]``; the list replaces the previous one. A command runs as a normal prompt whose
text starts with ``/name``: chassis only offers the names in the composer.

The filter lives here and nowhere else: a name that is not a plain command (Codex's
``$imagegen`` skills) and the commands chassis already drives from its own UI never reach a
picker. Typing a filtered name by hand still sends it to the agent.
"""

from __future__ import annotations

import re
from typing import Any

from ..runs.schemas import AgentCommand

#: The commands chassis drives from its own UI (model picker, effort, permission mode, …).
UI_COMMANDS = ("model", "effort", "plan", "rename", "login", "logout", "clear")

_PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]*$")


def parse_commands(value: Any) -> list[AgentCommand]:
    """The usable commands of one ``availableCommands`` value, in the agent's order."""
    if not isinstance(value, list):
        return []
    found: list[AgentCommand] = []
    seen: set[str] = set()
    for row in value:
        if not isinstance(row, dict):
            continue
        name = row.get("name")
        if not isinstance(name, str) or not _PLAIN_NAME.fullmatch(name):
            continue
        if name in UI_COMMANDS or name in seen:
            continue
        description = row.get("description")
        hint = row.get("input")
        hint = hint.get("hint") if isinstance(hint, dict) else None
        found.append(
            AgentCommand(
                name=name,
                description=description if isinstance(description, str) else "",
                hint=hint if isinstance(hint, str) and hint else None,
            )
        )
        seen.add(name)
    return found


def commands_from_update(update: dict[str, Any]) -> list[AgentCommand] | None:
    """The commands of one ``session/update``, or ``None`` for any other update."""
    if update.get("sessionUpdate") != "available_commands_update":
        return None
    return parse_commands(update.get("availableCommands"))
