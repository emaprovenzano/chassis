"""Chassis' own loggers: one key=value line per event, and two verbosity levels above info.

Levels: ``info`` (default) < ``debug`` < ``ai_supp`` (numeric 5, to follow a
user's test through ``server.log``).

Line shape, grep-friendly::

    2026-10-27T12:34:56.789+00:00 AI_SUPP chassis.sessions session=S-123 \
        event=session.created kind=worker connection=claude-pro

Rules for every call site: never log message text, file contents, environment values or secrets.
Values registered here as secrets (the connection keys resolved at spawn time) are masked in every
record by :class:`RedactFilter`, so an accidental log of one still never reaches ``server.log``.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from .redact import redact

ROOT = "chassis"
#: More verbose than ``debug``: every request, tool call, transition and applied option.
AI_SUPP = 5
_LEVELS = {"info": logging.INFO, "debug": logging.DEBUG, "ai_supp": AI_SUPP}
#: Substituted for a registered secret; never a partial value.
MASK = "<hidden>"
_SECRETS: set[str] = set()
_MIN_SECRET = 4
_FILTER: RedactFilter | None = None
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_BARE = re.compile(r"^[A-Za-z0-9._:/@+-]+$")

logging.addLevelName(AI_SUPP, "AI_SUPP")


def level_value(name: str | None) -> int:
    """The numeric level for a name; unknown or empty → ``info``."""
    return _LEVELS.get(name or "", logging.INFO)


class RedactFilter(logging.Filter):
    """Fill the event fields and replace every registered secret before any handler formats it."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        masked = mask(message)
        if masked != message:
            record.msg = masked
            record.args = ()
        if not hasattr(record, "session"):
            record.session = "-"
        if not hasattr(record, "event"):
            record.event = "-"
        return True


class LineFormatter(logging.Formatter):
    """``<ISO time> <LEVEL> <logger> session=<id|-> event=<name> k=v ...``."""

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
        # One record is one line: a request path or an error may carry a line break of its own.
        message = _CONTROL.sub(lambda c: f"\\x{ord(c[0]):02x}", record.getMessage())
        tail = f" {message}" if message else ""
        # uvicorn imports ``uvicorn.logging`` lazily and calls level 5 "TRACE"; the name we
        # print is ours whatever the registry says.
        level = "AI_SUPP" if record.levelno == AI_SUPP else record.levelname
        return (
            f"{stamp} {level} {record.name} "
            f"session={getattr(record, 'session', '-')} "
            f"event={getattr(record, 'event', '-')}{tail}"
        )


def mask(text: str) -> str:
    """*text* with every registered secret replaced by :data:`MASK`, then what looks like one."""
    for secret in sorted(_SECRETS, key=len, reverse=True):
        if secret in text:
            text = text.replace(secret, MASK)
    return redact(text)


def register_secret(value: str | None) -> None:
    """Remember *value* so it can never be written to a log."""
    if isinstance(value, str) and len(value) >= _MIN_SECRET:
        _SECRETS.add(value)


def get(name: str) -> logging.Logger:
    """The ``chassis.<name>`` logger."""
    return logging.getLogger(f"{ROOT}.{name}")


def event(
    area: str,
    name: str,
    *,
    session: str | None = None,
    level: int = logging.DEBUG,
    exc_info: BaseException | bool | None = None,
    **fields: Any,
) -> None:
    """One line: ``event=<name> k=v ...`` at *level* (debug unless stated)."""
    logger = get(area)
    if not logger.isEnabledFor(level):
        return
    message = _fields(fields)
    logger.log(
        level,
        message,
        extra={"session": session or "-", "event": name},
        exc_info=exc_info,
    )


def configure(level: str = "info") -> None:
    """Apply *level* to the ``chassis`` tree and install the redacting formatter once."""
    global _FILTER
    # uvicorn registers its own level 5 as "TRACE" at import; ours must win at startup.
    logging.addLevelName(AI_SUPP, "AI_SUPP")
    chosen = level_value(level)
    logger = logging.getLogger(ROOT)
    logger.setLevel(chosen)
    if _FILTER is None:
        _FILTER = RedactFilter()
    if not logger.handlers:
        # Uvicorn configures its own loggers only: without this handler the chassis lines would
        # only reach the "last resort" stderr printer.
        stream = logging.StreamHandler()
        stream.setFormatter(LineFormatter())
        stream.addFilter(_FILTER)
        logger.addHandler(stream)
    for handler in logging.getLogger().handlers:
        if _FILTER not in handler.filters:
            handler.addFilter(_FILTER)
    for handler in logger.handlers:
        if _FILTER not in handler.filters:
            handler.addFilter(_FILTER)
        if not isinstance(handler.formatter, LineFormatter):
            handler.setFormatter(LineFormatter())


def clear_secrets() -> None:
    """Forget every registered secret (tests)."""
    _SECRETS.clear()


def _fields(fields: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, value in fields.items():
        if value is None:
            continue
        parts.append(f"{key}={_value(value)}")
    return " ".join(parts)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if not text:
        return '""'
    if _BARE.fullmatch(text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
