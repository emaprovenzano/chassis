"""Errors, constants and small helpers shared by the ACP engine modules."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .guard import acp_write_path

MODE_PLAN = "plan"


MODE_FALLBACKS = ("build", "default", "agent", "code")


class AcpStartError(RuntimeError):
    """The agent could not be started, or a requested setting is not advertised."""


def guard_path(
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    cwd: Path,
) -> str | None:
    path = acp_write_path(tool_call, tool_input, cwd)
    return str(path) if path is not None else None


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
