"""Replacing a file that another thread may be reading at that moment."""

from __future__ import annotations

import os
import time
from pathlib import Path

from .procs import WINDOWS

#: Windows refuses to replace a file while a reader has it open; the reader lets go in
#: milliseconds, so the replace is retried for about a second (a poll of the run, 20 times a
#: second, made the status write fail and the session end in ``error``).
ATTEMPTS = 20
PAUSE_S = 0.05


def replace(src: Path, dst: Path) -> None:
    """``os.replace``; on Windows a sharing violation is retried before it is raised."""
    for attempt in range(ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not WINDOWS or attempt == ATTEMPTS - 1:
                raise
            time.sleep(PAUSE_S)
