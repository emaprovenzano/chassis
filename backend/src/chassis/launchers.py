"""Desktop launchers and their icons on Linux, Windows and macOS."""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .app import find_ui_dir
from .core import safefs, userdirs

DESKTOP_FILE = "chassis.desktop"
ICON_NAME = "chassis"
ICON_FILES = (
    ("icons/icon-512.png", "hicolor/512x512/apps"),
    ("icons/icon-192.png", "hicolor/192x192/apps"),
    ("icons/icon.svg", "hicolor/scalable/apps"),
)
DESKTOP_MARKER = "X-Chassis=true"
WINDOWS_SHORTCUT = "chassis.lnk"
WINDOWS_DESCRIPTION = "chassis launcher"
WINDOWS_ICO = "chassis.ico"
MAC_APP_NAME = "chassis.app"
MAC_BUNDLE_ID = "ai.chassis.launcher"
MAC_EXECUTABLE = "chassis"
MAC_ICON = "chassis.icns"
NO_UI_LINE = "no UI build found: the launcher has no icon (run scripts/build-ui.sh)"

_WINDOWS_CREATE = """$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($env:CHASSIS_LNK)
$shortcut.TargetPath = $env:CHASSIS_TARGET
$shortcut.Arguments = $env:CHASSIS_ARGS
$shortcut.WorkingDirectory = $env:CHASSIS_CWD
$shortcut.Description = $env:CHASSIS_DESC
if ($env:CHASSIS_ICON) { $shortcut.IconLocation = $env:CHASSIS_ICON }
$shortcut.Save()
"""

_WINDOWS_UNINSTALL = """$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $env:CHASSIS_LNK)) { exit 3 }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($env:CHASSIS_LNK)
if ($shortcut.Description -ne $env:CHASSIS_DESC) { exit 2 }
if ($env:CHASSIS_DRY_RUN -ne '1') { Remove-Item -LiteralPath $env:CHASSIS_LNK -Force }
exit 0
"""


def data_home() -> Path:
    value = os.environ.get("XDG_DATA_HOME", "")
    if value.strip() and Path(value).is_absolute():
        return Path(value)
    return Path.home() / ".local" / "share"


def _exec_quote(arg: str) -> str:
    if arg and all(c.isalnum() or c in "-_./:=@%+," for c in arg):
        return arg
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def desktop_entry(chassis: str) -> str:
    exec_line = " ".join(_exec_quote(a) for a in (chassis, "start"))
    return (
        "[Desktop Entry]\nType=Application\nName=chassis\n"
        "Comment=Local workbench over agent CLIs with one shared project memory\n"
        f"Exec={exec_line}\nIcon={ICON_NAME}\nTerminal=false\nCategories=Development;\n"
        f"{DESKTOP_MARKER}\n"
    )


def ico_bytes(png: bytes) -> bytes:
    """One-image ICO with a 6-byte header, one 16-byte entry and the PNG as it is."""
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 192, 192, 0, 0, 1, 32, len(png), 22)
    return header + entry + png


def icns_bytes(png: bytes) -> bytes:
    """An ICNS file with one ``ic09`` block holding the PNG as it is."""
    block = b"ic09" + struct.pack(">I", 8 + len(png)) + png
    return b"icns" + struct.pack(">I", 8 + len(block)) + block


def mac_plist(version: str | None = None) -> dict[str, Any]:
    current = __version__ if version is None else version
    return {
        "CFBundleName": "chassis",
        "CFBundleIdentifier": MAC_BUNDLE_ID,
        "CFBundleShortVersionString": current,
        "CFBundleVersion": current,
        "CFBundleExecutable": MAC_EXECUTABLE,
        "CFBundleIconFile": MAC_ICON,
        "XChassis": True,
    }


def plist_bytes(version: str | None = None) -> bytes:
    return plistlib.dumps(mac_plist(version), fmt=plistlib.FMT_XML)


def mac_script(chassis: str) -> str:
    return (
        f'#!/bin/sh\nexec "${{SHELL:-/bin/zsh}}" -ilc \'exec "$0" start\' {shlex.quote(chassis)}\n'
    )


def windows_shortcut_values(python: str, home: Path, icon: Path | None) -> dict[str, str]:
    return {
        "target": str(Path(python).with_name("pythonw.exe")),
        "arguments": "-P -m chassis start",
        "working_directory": str(home),
        "description": WINDOWS_DESCRIPTION,
        "icon": f"{icon},0" if icon is not None else "",
    }


def _install_linux(exe: str, ui_dir: Path | None) -> list[str]:
    home = data_home()
    entry = home / "applications" / DESKTOP_FILE
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(exe), encoding="utf-8", newline="\n")
    written = [f"launcher: {entry}"]
    ui = ui_dir if ui_dir is not None else find_ui_dir()
    for source, target in ICON_FILES:
        if ui is None or not (ui / source).is_file():
            continue
        dest = home / "icons" / target / (ICON_NAME + Path(source).suffix)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ui / source, dest)
        written.append(f"icon: {dest}")
    if len(written) == 1:
        written.append(NO_UI_LINE)
    return written


def _uninstall_linux(dry_run: bool) -> list[str]:
    home = data_home()
    entry = home / "applications" / DESKTOP_FILE
    removed: list[str] = []
    try:
        if DESKTOP_MARKER not in entry.read_text(encoding="utf-8"):
            return [f"{entry} was not written by chassis: left alone"]
    except OSError:
        return ["no chassis launcher installed"]
    if not dry_run:
        entry.unlink()
    removed.append(f"launcher: {entry}")
    for source, target in ICON_FILES:
        icon = home / "icons" / target / (ICON_NAME + Path(source).suffix)
        if icon.is_file():
            if not dry_run:
                icon.unlink()
            removed.append(f"icon: {icon}")
    return removed


def _windows_start_menu() -> Path:
    appdata = os.environ.get("APPDATA", "")
    base = Path(appdata) if appdata.strip() else Path.home() / "AppData" / "Roaming"
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _powershell(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    exe = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
    try:
        done = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-Command", script],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(str(exc)) from exc
    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip() or f"powershell exited {done.returncode}"
        raise RuntimeError(message)
    return done


def _install_windows(exe: str, ui_dir: Path | None) -> list[str]:
    del exe  # the shortcut runs pythonw next to this interpreter
    ui = ui_dir if ui_dir is not None else find_ui_dir()
    icon: Path | None = None
    if ui is not None and (ui / "icons" / "icon-192.png").is_file():
        icon = userdirs.data_dir() / WINDOWS_ICO
        icon.parent.mkdir(parents=True, exist_ok=True)
        icon.write_bytes(ico_bytes((ui / "icons" / "icon-192.png").read_bytes()))
    values = windows_shortcut_values(sys.executable, Path.home(), icon)
    folder = _windows_start_menu()
    lnk = folder / WINDOWS_SHORTCUT
    folder.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "CHASSIS_LNK": str(lnk),
        "CHASSIS_TARGET": values["target"],
        "CHASSIS_ARGS": values["arguments"],
        "CHASSIS_CWD": values["working_directory"],
        "CHASSIS_DESC": values["description"],
        "CHASSIS_ICON": values["icon"],
    }
    _powershell(_WINDOWS_CREATE, env)
    written = [f"launcher: {lnk}"]
    if icon is not None:
        written.append(f"icon: {icon}")
    else:
        written.append(NO_UI_LINE)
    return written


def _uninstall_windows(dry_run: bool) -> list[str]:
    lnk = _windows_start_menu() / WINDOWS_SHORTCUT
    env = {
        **os.environ,
        "CHASSIS_LNK": str(lnk),
        "CHASSIS_DESC": WINDOWS_DESCRIPTION,
        "CHASSIS_DRY_RUN": "1" if dry_run else "",
    }
    exe = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
    try:
        done = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_UNINSTALL],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(str(exc)) from exc
    if done.returncode == 3:
        return ["no chassis launcher installed"]
    if done.returncode == 2:
        return [f"{lnk} was not written by chassis: left alone"]
    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip() or f"powershell exited {done.returncode}"
        raise RuntimeError(message)
    lines = [f"launcher: {lnk}"]
    icon = userdirs.data_dir() / WINDOWS_ICO
    if icon.is_file():
        if not dry_run:
            icon.unlink()
        lines.append(f"icon: {icon}")
    return lines


def _mac_app() -> Path:
    return Path.home() / "Applications" / MAC_APP_NAME


def _install_mac(exe: str, ui_dir: Path | None) -> list[str]:
    app = _mac_app()
    if app.is_symlink():
        raise RuntimeError(f"{app} is a link: left alone")
    contents = app / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    for folder in (macos, resources):
        folder.mkdir(parents=True, exist_ok=True)
    (contents / "Info.plist").write_bytes(plist_bytes())
    script = macos / MAC_EXECUTABLE
    script.write_text(mac_script(exe), encoding="utf-8", newline="\n")
    script.chmod(0o755)
    written = [f"launcher: {app}"]
    ui = ui_dir if ui_dir is not None else find_ui_dir()
    if ui is not None and (ui / "icons" / "icon-512.png").is_file():
        icon = resources / MAC_ICON
        icon.write_bytes(icns_bytes((ui / "icons" / "icon-512.png").read_bytes()))
        written.append(f"icon: {icon}")
    else:
        written.append(NO_UI_LINE)
    return written


def _uninstall_mac(dry_run: bool) -> list[str]:
    app = _mac_app()
    if app.is_symlink():
        return [f"{app} is a link: left alone"]
    if not app.exists():
        return ["no chassis launcher installed"]
    try:
        data = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return [f"{app} was not written by chassis: left alone"]
    if not isinstance(data, dict) or data.get("XChassis") is not True:
        return [f"{app} was not written by chassis: left alone"]
    if not dry_run:
        safefs.remove(app.parent, app)
    return [f"launcher: {app}"]


def desktop_install(
    chassis: str | None, ui_dir: Path | None = None, *, platform: str | None = None
) -> list[str]:
    """Write the launcher and its icons for this system; returns the lines to print."""
    exe = chassis or shutil.which("chassis")
    if exe is None:
        raise FileNotFoundError("chassis is not on PATH: install it first (see the README)")
    resolved = str(Path(exe).resolve())
    current = sys.platform if platform is None else platform
    if current.startswith("win"):
        return _install_windows(resolved, ui_dir)
    if current == "darwin":
        return _install_mac(resolved, ui_dir)
    return _install_linux(resolved, ui_dir)


def desktop_uninstall(dry_run: bool = False, *, platform: str | None = None) -> list[str]:
    """Remove the launcher and icons chassis wrote; a launcher not made by chassis stays."""
    current = sys.platform if platform is None else platform
    if current.startswith("win"):
        return _uninstall_windows(dry_run)
    if current == "darwin":
        return _uninstall_mac(dry_run)
    return _uninstall_linux(dry_run)


__all__ = [
    "DESKTOP_FILE",
    "DESKTOP_MARKER",
    "ICON_FILES",
    "ICON_NAME",
    "desktop_entry",
    "desktop_install",
    "desktop_uninstall",
    "ico_bytes",
    "icns_bytes",
    "mac_plist",
    "mac_script",
    "plist_bytes",
    "windows_shortcut_values",
]
