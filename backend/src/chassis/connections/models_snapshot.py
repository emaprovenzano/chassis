"""``models_helper.json``: what every connection last reported.

Written on every good probe, overwritten per connection: the models (id, display name, efforts),
the capabilities, the agent's own commands and a timestamp. When a connection cannot be asked,
its entry is what the UI shows, marked as not refreshed. chassis keeps no list of its own.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..core import userdirs
from ..core.timeutil import now_iso
from ..engines.probe import HarnessFacts

FILE_NAME = "models_helper.json"


def default_snapshot_file() -> Path:
    return userdirs.state_dir() / FILE_NAME


class ModelsSnapshot:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_snapshot_file()

    def record(self, connection_id: str, facts: HarnessFacts) -> None:
        """Replace that connection's entry; the others stay."""
        data = self._read()
        connections = data.setdefault("connections", {})
        stamp = now_iso()
        wire = facts.as_dict()
        models = [
            {
                "id": row["id"],
                "label": row["label"],
                "efforts": wire["efforts"].get(row["id"], []),
                "context_window": wire["context_windows"].get(row["id"]),
                "section": wire["sections"].get(row["id"]),
            }
            for row in wire["models"]
        ]
        capabilities = {**wire["capabilities"], "modes": wire["modes"]}
        connections[connection_id] = {
            "updated": stamp,
            "models": models,
            "capabilities": capabilities,
            "commands": wire["commands"],
        }
        data["updated"] = stamp
        self._write(data)

    def facts(self, connection_id: str) -> HarnessFacts | None:
        """What the connection last reported, ``None`` when there is no usable entry."""
        entry = self._read().get("connections", {}).get(connection_id)
        if not isinstance(entry, dict) or not isinstance(entry.get("capabilities"), dict):
            return None
        rows = [row for row in entry.get("models") or () if isinstance(row, dict)]
        capabilities = entry["capabilities"]
        return HarnessFacts.from_dict(
            {
                "capabilities": capabilities,
                "models": rows,
                "efforts": {row.get("id"): row.get("efforts") for row in rows},
                "context_windows": {
                    row.get("id"): row.get("context_window")
                    for row in rows
                    if row.get("context_window") is not None
                },
                "sections": {
                    row.get("id"): row.get("section")
                    for row in rows
                    if isinstance(row.get("section"), str) and row.get("section")
                },
                "modes": capabilities.get("modes"),
                "commands": entry.get("commands") or [],
            }
        )

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or not isinstance(data.get("connections", {}), dict):
            return {}
        return data

    def _write(self, data: dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            # A snapshot that cannot be written must never break the picker.
            return
