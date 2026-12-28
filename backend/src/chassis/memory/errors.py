"""Errors the memory repository raises and the layers above catch."""

from __future__ import annotations

from typing import Any


class StoreError(Exception):
    """A rejected operation; ``code`` is short and machine-readable."""

    def __init__(self, code: str, **extra: Any) -> None:
        super().__init__(code)
        self.code = code
        self.extra = extra

    def payload(self) -> dict[str, Any]:
        return {"error": self.code, **self.extra}
