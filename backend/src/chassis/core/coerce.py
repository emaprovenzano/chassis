"""Reading loosely typed JSON values (log lines, payloads) without surprises."""

from __future__ import annotations

from typing import Any


def as_float(value: Any) -> float | None:
    """A number as a float; a bool or anything else is ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def as_str(value: Any) -> str | None:
    """*value* when it is a string, else ``None``."""
    return value if isinstance(value, str) else None
