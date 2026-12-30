"""Errors, constants and small helpers shared by the ACP engine modules."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .guard import acp_write_paths

#: The agent's own plan mode id: never offered by chassis. Kept to leave an agent's own plan
#: mode at start and to pick a read-only mode for a session without tools (memory extraction).
MODE_PLAN = "plan"
#: The read-only mode id some agents advertise for a session that must not write.
READ_ONLY_MODE = "read-only"


MODE_FALLBACKS = ("build", "default", "agent", "code")


class AcpStartError(RuntimeError):
    """The agent could not be started, or a requested setting is not advertised."""


def guard_path(
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    cwd: Path,
    refused: str | None = None,
) -> str | None:
    """The refused path when known, else the first path the request names."""
    if refused is not None:
        return refused
    paths = acp_write_paths(tool_call, tool_input, cwd)
    return str(paths[0]) if paths else None


def text_of(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def elapsed_ms(since: float) -> int:
    """Milliseconds since *since* (``time.monotonic()``), as an int."""
    return int((time.monotonic() - since) * 1000)


def chassis_version() -> str:
    try:
        from .. import __version__
    except ImportError:  # pragma: no cover
        return "0"
    return str(__version__)
