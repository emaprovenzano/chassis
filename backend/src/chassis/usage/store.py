"""``<state>/usage.json``: the last good figures of each source, per connection.

The file is only a cache: the live source still works when it cannot be written.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class UsageStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = Path(path).expanduser() if path else None
        self._data = self._load()
        self._lock = threading.Lock()

    def get(self, kind: str, connection_id: str) -> dict[str, Any] | None:
        with self._lock:
            section = self._data.get(kind)
            entry = section.get(connection_id) if isinstance(section, dict) else None
        return entry if isinstance(entry, dict) else None

    def put(self, kind: str, connection_id: str, value: dict[str, Any]) -> None:
        with self._lock:
            section = self._data.setdefault(kind, {})
            if section.get(connection_id) == value:
                return
            section[connection_id] = value
            self._write()

    def _load(self) -> dict[str, Any]:
        if self._path is None:
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass  # the figures are only a cache; the live source still works
