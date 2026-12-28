"""Mask credentials before run data leaves the API."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..core.redact import SECRET_KEY, SECRET_PATTERNS, redact

__all__ = ["SECRET_PATTERNS", "Redactor", "redact", "redact_value"]


def _hidden(key: object, item: Any) -> str | None:
    """``***`` for the text of a field named like a credential (``{"password": ...}``)."""
    named = isinstance(key, str) and SECRET_KEY.fullmatch(key) is not None
    return "***" if named and isinstance(item, str) and item else None


def redact_value(value: Any) -> Any:
    """Recursively redact every string inside lists and dicts."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    if isinstance(value, dict):
        return {key: _hidden(key, item) or redact_value(item) for key, item in value.items()}
    return value


class Redactor:
    """Redact patterns plus the literal values of connection secrets.

    Connection keys often do not match :data:`SECRET_PATTERNS` (for example a
    DeepSeek key is not an ``sk-`` token), so the resolved values are replaced
    verbatim as well. Longest values are replaced first so overlapping
    secrets cannot leave a suffix behind.
    """

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        unique = {secret for secret in secrets if secret}
        self._secrets = tuple(sorted(unique, key=len, reverse=True))

    def text(self, text: str) -> str:
        """Return *text* with patterns and literal secrets masked."""
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return redact(text)

    def value(self, value: Any) -> Any:
        """Recursively redact every string inside lists and dicts."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.value(item) for item in value)
        if isinstance(value, dict):
            return {key: _hidden(key, item) or self.value(item) for key, item in value.items()}
        return value
