"""The OS-native "choose a folder" (or a backup file) dialog, opened by the local server for the UI.

The server runs on the user's machine, so it can show the real dialog: ``zenity`` or
``kdialog`` on Linux, ``osascript`` on macOS, PowerShell on Windows. When none exists the UI
falls back to typing the path. The xdg-desktop-portal FileChooser is not used: it answers
through a D-Bus signal that the standard tools cannot wait for.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

#: The Linux programs that can show the dialog, in the order they are tried (one is enough).
LINUX_TOOLS = ("zenity", "kdialog")
TITLE = "Choose the project folder"
FILE_TITLE = "Choose the backup file"
#: The kind of file the file mode offers first (the memory backup, ``.bundle``).
FILE_EXTENSION = "bundle"
TIMEOUT_S = 600
POWERSHELL_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; "
    "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
    f"$d.Description = '{TITLE}'; "
    "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.SelectedPath }"
)
POWERSHELL_FILE_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; "
    "$d = New-Object System.Windows.Forms.OpenFileDialog; "
    f"$d.Title = '{FILE_TITLE}'; "
    f"$d.Filter = 'Memory backup (*.{FILE_EXTENSION})|*.{FILE_EXTENSION}|All files (*.*)|*.*'; "
    "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.FileName }"
)


class NoDialog(Exception):
    """No native folder dialog is available on this machine."""


def build_command(
    platform: str,
    which: Callable[[str], str | None],
    start: Path | None = None,
    *,
    file: bool = False,
) -> list[str] | None:
    """The command that prints the chosen folder (``file``: a ``.bundle`` file) on stdout, or None
    when no tool exists."""
    folder = str(start) if start is not None and start.is_dir() else str(Path.home())
    title = FILE_TITLE if file else TITLE
    if platform == "darwin":
        if which("osascript") is None:
            return None
        if file:
            script = (
                f'POSIX path of (choose file with prompt "{title}" of type {{"{FILE_EXTENSION}"}})'
            )
        else:
            script = f'POSIX path of (choose folder with prompt "{title}")'
        return ["osascript", "-e", script]
    if platform.startswith("win"):
        shell = which("powershell") or which("pwsh")
        return (
            [shell, "-NoProfile", "-Command", POWERSHELL_FILE_SCRIPT if file else POWERSHELL_SCRIPT]
            if shell
            else None
        )
    if which("zenity"):
        if file:
            return [
                "zenity",
                "--file-selection",
                f"--title={title}",
                f"--filename={folder.rstrip('/')}/",
                f"--file-filter=Memory backup | *.{FILE_EXTENSION}",
                "--file-filter=All files | *",
            ]
        return [
            "zenity",
            "--file-selection",
            "--directory",
            f"--title={title}",
            f"--filename={folder.rstrip('/')}/",
        ]
    if which("kdialog"):
        if file:
            return [
                "kdialog",
                "--title",
                title,
                "--getopenfilename",
                folder,
                f"*.{FILE_EXTENSION}|Memory backup\n*|All files",
            ]
        return ["kdialog", "--title", title, "--getexistingdirectory", folder]
    return None


def choose_folder(
    start: Path | None = None,
    *,
    file: bool = False,
    platform: str = sys.platform,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str | None:
    """The folder (``file``: the file) the user picked, or None when they cancelled. Raises
    ``NoDialog``."""
    command = build_command(platform, which, start, file=file)
    if command is None:
        raise NoDialog("no folder dialog available")
    try:
        result = run(command, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NoDialog(str(exc)) from None
    chosen = result.stdout.strip()
    if result.returncode != 0 or not chosen:
        return None  # cancelled (zenity and kdialog exit 1, osascript errors with -128)
    return str(Path(chosen).expanduser())
