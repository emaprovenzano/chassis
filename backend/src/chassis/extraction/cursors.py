"""Where each session's extraction stopped: the index of the first run-log line not read yet."""

from __future__ import annotations

import json
from pathlib import Path

from ..core import atomic


class Cursors:
    """``<state>/extraction.json``: ``{"cursors": {session id: line index}}``."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _read(self) -> dict[str, int]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        found = data.get("cursors") if isinstance(data, dict) else None
        if not isinstance(found, dict):
            return {}
        return {k: v for k, v in found.items() if isinstance(v, int) and not isinstance(v, bool)}

    def get(self, session_id: str) -> int:
        return self._read().get(session_id, 0)

    def set(self, session_id: str, line: int) -> None:
        cursors = self._read()
        cursors[session_id] = line
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.tmp")
        tmp.write_text(json.dumps({"cursors": cursors}), encoding="utf-8")
        atomic.replace(tmp, self.path)
