"""ACP permissions: answer a request with one of the options the agent actually offered.

chassis keeps "always" itself, with exactly the scope its card showed (``always_scope.py``):
an agent is never sent its own ``allow_always`` option, whose wider scope chassis cannot see.
A one-off "allow" is answered with ``allow_once`` or cancelled; "allow_always" is the same
one-off on the agent's side. A "deny" may fall back to ``reject_always`` (a narrower refusal,
not a permission).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

#: Chassis decision -> option kinds to look for, in order of preference.
PREFERRED_KINDS: dict[str, tuple[str, ...]] = {
    "allow": ("allow_once",),
    # The agent only gets a one-off: chassis remembers "always" by itself.
    "allow_always": ("allow_once",),
    "deny": ("reject_once", "reject_always"),
}


def option_for_decision(
    options: Sequence[dict[str, Any]] | None, decision: str
) -> tuple[dict[str, Any] | None, str | None]:
    """The offered option matching *decision* and its ``optionId``, or ``(None, None)``.

    The answer to ``session/request_permission`` may only name an ``optionId`` the agent
    offered; when it offered nothing suitable the request is cancelled instead.
    """
    kinds = PREFERRED_KINDS.get(decision, ())
    for kind in kinds:
        for option in options or ():
            option_id = option.get("optionId")
            if option.get("kind") == kind and isinstance(option_id, str) and option_id:
                return option, option_id
    return None, None


def outcome_for_decision(options: Sequence[dict[str, Any]] | None, decision: str) -> dict[str, str]:
    """The ACP ``RequestPermissionOutcome`` for a chassis decision."""
    _option, option_id = option_for_decision(options, decision)
    if option_id is None:
        return {"outcome": "cancelled"}
    return {"outcome": "selected", "optionId": option_id}
