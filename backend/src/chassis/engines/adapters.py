"""ACP adapters that chassis installs once from npm, instead of ``npx`` on every start.

A harness row with ``package = "name@version"`` is installed at first use into
``<data dir>/agents/<name>@<version>/`` and its bin (the row's ``command``) is spawned from there.
A new pinned version installs next to the old one; nothing deletes the old one. The install runs
under a file lock, so two sessions (or a session and a probe child) starting together install once.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

from ..core import userdirs
from ..core.filelock import file_lock
from ..core.procs import resolve_executable, spawn_argv
from .acp_common import AcpStartError
from .harnesses import Harness

INSTALL_TIMEOUT_S = 300.0
STDERR_LINES = 5


def adapter_dir(harness: Harness) -> Path:
    """Where the pinned package lives: ``@scope/name@1.2.3`` becomes ``scope__name@1.2.3``."""
    return userdirs.data_dir() / "agents" / harness.package.lstrip("@").replace("/", "__")


def installed_bin(harness: Harness) -> str | None:
    """The full path of the installed bin, or ``None`` while the adapter is not installed."""
    return shutil.which(harness.command, path=str(adapter_dir(harness) / "node_modules" / ".bin"))


def adapter_command(harness: Harness) -> str:
    """The program to spawn for a harness with a package; it must be installed already."""
    found = installed_bin(harness)
    if found is None:
        raise AcpStartError(f"the {harness.label} adapter is not installed yet")
    return found


def _install(harness: Harness) -> None:
    directory = adapter_dir(harness)
    with file_lock(directory.with_name(f"{directory.name}.lock")):
        if installed_bin(harness) is not None:  # another start installed it while this one waited
            return
        try:
            npm = resolve_executable("npm")
        except FileNotFoundError:
            raise AcpStartError(
                f"npm not found: install Node.js to run {harness.label} (it brings npm)"
            ) from None
        directory.mkdir(parents=True, exist_ok=True)
        argv = spawn_argv(
            npm,
            [
                "install",
                "--prefix",
                str(directory),
                "--omit=optional",
                "--no-audit",
                "--no-fund",
                harness.package,
            ],
        )
        try:
            done = subprocess.run(  # noqa: S603 - argv is a list, the package is pinned in the table
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=INSTALL_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise AcpStartError(f"install failed: {exc}") from None
        if done.returncode != 0 or installed_bin(harness) is None:
            tail = "\n".join(
                (done.stderr or done.stdout or "").strip().splitlines()[-STDERR_LINES:]
            )
            raise AcpStartError(f"install failed: {tail or 'npm printed nothing'}")


async def ensure_adapter(harness: Harness) -> None:
    """Install the harness's pinned package if it is not there yet; a no-op for other rows."""
    if harness.package and installed_bin(harness) is None:
        await asyncio.to_thread(_install, harness)
