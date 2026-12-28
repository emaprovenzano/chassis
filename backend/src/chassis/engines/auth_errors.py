"""An agent's login error, said once and readably: "<Provider> login expired: run <command>"."""

from __future__ import annotations

import re

from .harnesses import load_harnesses

#: What the agents say when their login is gone (Claude Code: "OAuth session expired and could not
#: be refreshed", "Invalid authentication credentials", "Please run /login").
AUTH_ERROR = re.compile(
    r"oauth (session|token)[^.]{0,40}expired|invalid authentication credentials"
    r"|authentication_error"
    r"|please run /login|not logged in|login (has )?expired|session expired",
    re.IGNORECASE,
)


def login_state_error(text: str | None) -> str | None:
    """``expired`` or ``signed_out`` when *text* is an agent's login error, else ``None``."""
    if not text or not AUTH_ERROR.search(text):
        return None
    return "expired" if "expired" in text.lower() else "signed_out"


def login_expired_line(harness_id: str | None, text: str | None) -> str | None:
    """The one line to show instead of *text*, or ``None`` when *text* is not a login error."""
    if not text or not AUTH_ERROR.search(text):
        return None
    harness = load_harnesses().find(harness_id)
    if harness is None:
        return None
    return (
        f"{harness.label} login expired: run {harness.login_hint}"
        if harness.login_hint
        else f"{harness.label} login expired: sign in again from its own settings"
    )
