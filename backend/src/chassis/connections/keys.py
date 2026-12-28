"""Key checks that run in the probe child.

This process never resolves a key: everything here either asks the child or only carries a
reference.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .connection import Connection, secret_reference, shell_command_for_variable
from .schemas import SecretRef

#: The probe child: one action, one request on stdin, one result dict .
ProbeChild = Callable[[str, dict[str, Any]], dict[str, Any]]


def secret_payload(secret: SecretRef | None) -> dict[str, str]:
    """The reference as the probe child reads it; never a value."""
    if secret is None:
        return {}
    if secret.keyring:
        return {"keyring": secret.keyring}
    command = (secret.command or "").strip()
    if command:
        return {"command": command}
    variable = (secret.env_name or "").strip()
    if variable:
        return {"command": shell_command_for_variable(variable)}
    return {}


def key_status(run_child: ProbeChild, connection: Connection) -> dict[str, Any]:
    """Ask the child whether this connection's key resolves right now."""
    result = run_child(
        "status",
        {"connection": connection.id, "secret": secret_reference(connection)},
    )
    return {
        "ok": bool(result.get("ok")),
        "case": result.get("case"),
        "details": result.get("details"),
    }
