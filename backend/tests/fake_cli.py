"""A fake CLI for tests: a sh script on POSIX and a .cmd file on Windows."""

from __future__ import annotations

import sys
from pathlib import Path


def fake_cli(folder: Path, name: str, output: str = "") -> Path:
    """A program called *name* in *folder* that prints *output*: a sh script, a .cmd on Windows."""
    if sys.platform == "win32":
        path = folder / f"{name}.cmd"
        script = "@echo off\r\n" + (f"echo {output}\r\n" if output else "")
        path.write_bytes(script.encode("utf-8"))
    else:
        path = folder / name
        script = "#!/bin/sh\n" + (f"echo '{output}'\n" if output else "")
        path.write_text(script, encoding="utf-8", newline="\n")
        path.chmod(0o755)
    return path
