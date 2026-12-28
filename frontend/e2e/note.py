#!/usr/bin/env python3
"""Queue one memory note for a synthetic project (the Memory badge and the Queue show it).

    python e2e/note.py <project-dir> "<text>"
"""

from __future__ import annotations

import sys
from pathlib import Path

from chassis.core.discovery import state_dir_for
from chassis.memory.staging import StagingQueue

project = Path(sys.argv[1]).resolve()
StagingQueue(state_dir_for(project) / "staging.sqlite").add(sys.argv[2], source="e2e")
