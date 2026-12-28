#!/usr/bin/env python3
"""Print a one-time login code for the e2e server (single use, like the CLI issues).

    python e2e/code.py <state-dir>
"""

from __future__ import annotations

import sys
from pathlib import Path

from chassis.core.auth import CodeStore

print(CodeStore(Path(sys.argv[1])).issue())
