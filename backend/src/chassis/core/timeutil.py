"""Datetime helpers shared by the run listings."""

from __future__ import annotations

from datetime import UTC, datetime


def aware(value: datetime) -> datetime:
    """*value* as a timezone-aware datetime (naive ones are taken as UTC)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def now_iso() -> str:
    """The current UTC time as an ISO string (microsecond precision)."""
    return datetime.now(UTC).isoformat()


def epoch(value: datetime) -> float:
    return aware(value).timestamp()
