"""An opt-in feed of Claude plan windows: a file the user's own script writes.

Set ``[usage] statusline_file = "<path>"`` in ``config.toml``. The file holds one line,
``five five_reset_epoch week week_reset_epoch``. Nothing reads it unless that key is set.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def parse_statusline_limits(text: str, *, now: float) -> tuple[list[dict[str, Any]], bool]:
    """Parse the file into ``(windows, valid)``.

    Expired windows (reset at or before *now*) are dropped. A malformed file yields no windows and
    ``valid=False``.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return [], False
    parts = lines[0].split()
    if len(parts) < 4:
        return [], False
    try:
        five, five_reset, week, week_reset = (float(part) for part in parts[:4])
    except ValueError:
        return [], False
    windows = [
        {
            "name": name,
            "used_percentage": used,
            "resets_at": datetime.fromtimestamp(reset, UTC).isoformat(),
        }
        for name, used, reset in (("5h", five, five_reset), ("week", week, week_reset))
        if reset > now
    ]
    return windows, True


def read_statusline(path: Path, *, now: float) -> tuple[list[dict[str, Any]], str | None]:
    """The windows of the file and when it was written; empty when it is missing or invalid."""
    try:
        text = path.read_text(encoding="utf-8")
        mtime = path.stat().st_mtime
    except OSError:
        return [], None
    windows, valid = parse_statusline_limits(text, now=now)
    return windows, datetime.fromtimestamp(mtime, UTC).isoformat() if valid else None
