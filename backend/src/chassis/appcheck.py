"""Can the chassis app load here? The system libraries of the Qt engine, checked before it starts.
Also, on Linux, the program behind the folder picker (zenity or kdialog).

The ``app`` extra ships Qt itself but not the system libraries under it (X11/Wayland, OpenGL,
NSS, fonts...). ``ldd`` on the Qt libraries and plugins lists every one that is missing in a
single run, so the user installs them once instead of finding them one crash at a time.
chassis never runs a package manager: it prints the command.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path

from .commands import output
from .projects import folderdialog

#: The files of the PyQt6 package (under ``Qt6/``) that need system libraries: the engine, its
#: helper process, and the plugins Qt loads by itself (``ldd`` of the libraries does not see them).
QT_FILES = (
    "lib/libQt6WebEngineCore.so.6",
    "lib/libQt6WebEngineWidgets.so.6",
    "libexec/QtWebEngineProcess",
    "plugins/platforms/libqxcb.so",
    "plugins/platforms/libqwayland.so",
    "plugins/wayland-graphics-integration-client/libqt-plugin-wayland-egl.so",
    "plugins/xcbglintegrations/libqxcb-egl-integration.so",
    "plugins/xcbglintegrations/libqxcb-glx-integration.so",
)
#: soname (or program name) -> package on (Fedora ``dnf``, Debian/Ubuntu ``apt``, Arch ``pacman``).
PACKAGES: dict[str, tuple[str, str, str]] = {
    "libEGL.so.1": ("libglvnd-egl", "libegl1", "libglvnd"),
    "libGL.so.1": ("libglvnd-glx", "libgl1", "libglvnd"),
    "libX11-xcb.so.1": ("libX11-xcb", "libx11-xcb1", "libx11"),
    "libX11.so.6": ("libX11", "libx11-6", "libx11"),
    "libXcomposite.so.1": ("libXcomposite", "libxcomposite1", "libxcomposite"),
    "libXdamage.so.1": ("libXdamage", "libxdamage1", "libxdamage"),
    "libXext.so.6": ("libXext", "libxext6", "libxext"),
    "libXfixes.so.3": ("libXfixes", "libxfixes3", "libxfixes"),
    "libXrandr.so.2": ("libXrandr", "libxrandr2", "libxrandr"),
    "libXtst.so.6": ("libXtst", "libxtst6", "libxtst"),
    "libasound.so.2": ("alsa-lib", "libasound2t64", "alsa-lib"),
    "libdbus-1.so.3": ("dbus-libs", "libdbus-1-3", "dbus"),
    "libfontconfig.so.1": ("fontconfig", "libfontconfig1", "fontconfig"),
    "libfreetype.so.6": ("freetype", "libfreetype6", "freetype2"),
    "libglib-2.0.so.0": ("glib2", "libglib2.0-0t64", "glib2"),
    "libgthread-2.0.so.0": ("glib2", "libglib2.0-0t64", "glib2"),
    "libgbm.so.1": ("mesa-libgbm", "libgbm1", "mesa"),
    "libnspr4.so": ("nspr", "libnspr4", "nspr"),
    "libnss3.so": ("nss", "libnss3", "nss"),
    "libnssutil3.so": ("nss-util", "libnss3", "nss"),
    "libsmime3.so": ("nss", "libnss3", "nss"),
    "libwayland-client.so.0": ("libwayland-client", "libwayland-client0", "wayland"),
    "libwayland-cursor.so.0": ("libwayland-cursor", "libwayland-cursor0", "wayland"),
    "libwayland-egl.so.1": ("libwayland-egl", "libwayland-egl1", "wayland"),
    "libxcb-cursor.so.0": ("xcb-util-cursor", "libxcb-cursor0", "xcb-util-cursor"),
    "libxcb-dri3.so.0": ("libxcb", "libxcb-dri3-0", "libxcb"),
    "libxcb-glx.so.0": ("libxcb", "libxcb-glx0", "libxcb"),
    "libxcb-icccm.so.4": ("xcb-util-wm", "libxcb-icccm4", "xcb-util-wm"),
    "libxcb-image.so.0": ("xcb-util-image", "libxcb-image0", "xcb-util-image"),
    "libxcb-keysyms.so.1": ("xcb-util-keysyms", "libxcb-keysyms1", "xcb-util-keysyms"),
    "libxcb-randr.so.0": ("libxcb", "libxcb-randr0", "libxcb"),
    "libxcb-render-util.so.0": (
        "xcb-util-renderutil",
        "libxcb-render-util0",
        "xcb-util-renderutil",
    ),
    "libxcb-render.so.0": ("libxcb", "libxcb-render0", "libxcb"),
    "libxcb-shape.so.0": ("libxcb", "libxcb-shape0", "libxcb"),
    "libxcb-shm.so.0": ("libxcb", "libxcb-shm0", "libxcb"),
    "libxcb-sync.so.1": ("libxcb", "libxcb-sync1", "libxcb"),
    "libxcb-util.so.1": ("xcb-util", "libxcb-util1", "xcb-util"),
    "libxcb-xfixes.so.0": ("libxcb", "libxcb-xfixes0", "libxcb"),
    "libxcb-xkb.so.1": ("libxcb", "libxcb-xkb1", "libxcb"),
    "libxcb.so.1": ("libxcb", "libxcb1", "libxcb"),
    "libxkbcommon-x11.so.0": ("libxkbcommon-x11", "libxkbcommon-x11-0", "libxkbcommon-x11"),
    "libxkbcommon.so.0": ("libxkbcommon", "libxkbcommon0", "libxkbcommon"),
    "libxkbfile.so.1": ("libxkbfile", "libxkbfile1", "libxkbfile"),
    "zenity": ("zenity", "zenity", "zenity"),  # the folder picker: a program, not a library
}
#: Package manager by distro family, in the column order of ``PACKAGES``.
INSTALL = {
    "dnf": "sudo dnf install -y",
    "apt": "sudo apt install -y",
    "pacman": "sudo pacman -S --needed",
}
FAMILIES = tuple(INSTALL)
DISTROS = {
    "fedora": "dnf", "rhel": "dnf", "centos": "dnf",
    "debian": "apt", "ubuntu": "apt",
    "arch": "pacman",
}  # fmt: skip
#: Names in ``PACKAGES`` that are programs, not shared libraries.
PROGRAMS = ("zenity",)
LABEL = "app"
WRAP = 72
BROWSER_CMD = "chassis --browser"


def distro_family(os_release: str) -> str | None:
    """``dnf``, ``apt`` or ``pacman`` from the text of ``/etc/os-release`` (``ID``, ``ID_LIKE``)."""
    fields: dict[str, str] = {}
    for raw in os_release.splitlines():
        key, _, value = raw.partition("=")
        fields[key.strip()] = value.strip().strip("\"'").lower()
    for name in [fields.get("ID", ""), *fields.get("ID_LIKE", "").split()]:
        if name in DISTROS:
            return DISTROS[name]
    return None


def qt_files() -> list[Path]:
    """The files of ``QT_FILES`` that this PyQt6 install has (none without the ``app`` extra)."""
    spec = importlib.util.find_spec("PyQt6")  # not imported: a broken Qt must not crash the CLI
    roots = list(spec.submodule_search_locations or []) if spec else []
    return [p for r in roots for f in QT_FILES if (p := Path(r) / "Qt6" / f).is_file()]


def missing_libraries(files: list[Path] | None = None) -> list[str]:
    """Every system library the Qt files need and the system lacks, from ``ldd`` (sorted).

    Not on Linux, or without ``ldd``: nothing is reported (the OpenGL probe still runs).
    """
    if not sys.platform.startswith("linux"):
        return []
    found: set[str] = set()
    for path in qt_files() if files is None else files:
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv, no shell
                ["ldd", str(path)], capture_output=True, text=True, timeout=30, check=False
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        found.update(x.split()[0] for x in out.splitlines() if x.endswith("not found"))
    return sorted(found)


def missing_programs(which: Callable[[str], str | None] = shutil.which) -> list[str]:
    """The folder-picker program when Linux has none of ``folderdialog.LINUX_TOOLS`` (else ``[]``).

    Only ``zenity`` is named: it is the one to install (same package name on every family); a
    ``kdialog`` already there is enough.
    """
    if not sys.platform.startswith("linux") or any(which(t) for t in folderdialog.LINUX_TOOLS):
        return []
    return [folderdialog.LINUX_TOOLS[0]]


def install_command(missing: list[str], family: str | None) -> str | None:
    """The package-manager line for *missing* (libraries with no known package are skipped)."""
    if family is None:
        return None
    column = FAMILIES.index(family)
    names = sorted({PACKAGES[s][column] for s in missing if s in PACKAGES})
    return f"{INSTALL[family]} {' '.join(names)}" if names else None


def report(missing: list[str], os_release: str | None = None) -> tuple[str, str, str]:
    """The ``output.emit`` row that says what is missing and how to install it: a short first
    line, the libraries wrapped, the command alone on its line, then the way out."""
    if os_release is None:
        try:
            os_release = Path("/etc/os-release").read_text(encoding="utf-8")
        except OSError:
            os_release = ""
    command = install_command(missing, distro_family(os_release))
    libraries = [name for name in missing if name not in PROGRAMS]
    lines: list[str] = []
    if libraries:
        count = f"{len(libraries)} system librar{'y' if len(libraries) == 1 else 'ies'}"
        verb = "is" if len(libraries) == 1 else "are"
        lines += [f"the chassis app needs {count} that {verb} missing:"]
        lines += textwrap.wrap(", ".join(libraries), WRAP)
    if len(libraries) < len(missing):
        tools = " or ".join(folderdialog.LINUX_TOOLS)
        subject = "the folder picker needs" if libraries else "the chassis app needs"
        lines.append(f"{subject} a program to choose folders, {tools}:")
    lines.append("install them with:" if command else "install them with your package manager.")
    return (
        "error",
        LABEL,
        output.block(
            LABEL,
            lines,
            bare=command,
            after=[f"then run chassis again, or use chassis in your browser: {BROWSER_CMD}"],
        ),
    )


def preflight() -> tuple[str, str, str] | None:
    """The row to print when the app cannot run here (missing libraries or folder picker)."""
    missing = [*missing_libraries(), *missing_programs()]
    return report(missing) if missing else None
