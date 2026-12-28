"""Opening chassis: the running instance, a standalone app window, the desktop launcher."""

from __future__ import annotations

import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from . import appwindow
from .app import find_ui_dir
from .commands import output
from .core import userdirs
from .core.auth import BROWSER_CODE_TTL_S, CodeStore, identity_proof, write_private
from .core.procs import group_kwargs, pid_alive
from .core.security import IDENTITY_PATH

SERVER_FILE = "server.json"
HOST = "127.0.0.1"
IDENTITY_TIMEOUT_S = 3.0
DESKTOP_FILE = "chassis.desktop"
ICON_NAME = "chassis"
ICON_FILES = (
    ("icons/icon-512.png", "hicolor/512x512/apps"),
    ("icons/icon-192.png", "hicolor/192x192/apps"),
    ("icons/icon.svg", "hicolor/scalable/apps"),
)
DESKTOP_MARKER = "X-Chassis=true"
OTHER_OS_HELP = (
    "chassis: no launcher is written on this system. Open chassis in Chrome, Edge or Brave "
    "and use the install icon in the address bar (Install chassis); "
    "`chassis open` opens the same standalone app."
)


# -- the running instance ---------------------------------------------------


def write_server_file(
    state_dir: Path, port: int, started_at: float | None = None, *, key: str = ""
) -> None:
    """*key*: the secret the server proves itself with (:func:`running_port`)."""
    userdirs.private_dir(state_dir)
    payload = {
        "port": port,
        "pid": os.getpid(),
        "started_at": time.time() if started_at is None else started_at,
        "key": key,
    }
    write_private(state_dir / SERVER_FILE, json.dumps(payload) + "\n")


def remove_server_file(state_dir: Path) -> None:
    path = state_dir / SERVER_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("pid") == os.getpid():
        path.unlink(missing_ok=True)


def _server_file(state_dir: Path) -> tuple[int, int, str] | None:
    """``(port, pid, key)`` of ``server.json``; a crash leaves the file behind."""
    try:
        data = json.loads((state_dir / SERVER_FILE).read_text(encoding="utf-8"))
        return int(data["port"]), int(data["pid"]), str(data.get("key") or "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def running_port(state_dir: Path) -> int | None:
    """The port of the live instance, or None.

    The process id and the port of a crashed server may belong to another program by now, which
    would get a login code or a signal: what listens has to prove that it is the server.
    """
    port = listening_port(state_dir)
    found = _server_file(state_dir)
    if port is None or found is None or not found[2]:
        return None
    nonce = secrets.token_hex(16)
    conn = http.client.HTTPConnection(HOST, port, timeout=IDENTITY_TIMEOUT_S)
    try:
        conn.request("GET", f"{IDENTITY_PATH}?nonce={nonce}")
        answer = conn.getresponse().read(64).decode("ascii", "replace")
    except (OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()
    proof = identity_proof(found[2], port, nonce)
    return port if secrets.compare_digest(answer.encode(), proof.encode()) else None


def listening_port(state_dir: Path) -> int | None:
    """The port of ``server.json`` while its process lives and something listens there. Enough to
    see the server go away; nothing secret may be sent on its word (:func:`running_port`)."""
    found = _server_file(state_dir)
    if found is None:
        return None
    port, pid, _key = found
    if not pid_alive(pid):
        return None
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return port
    except OSError:
        return None


# -- opening a URL ----------------------------------------------------------

Which = Callable[[str], str | None]
Spawn = Callable[[list[str]], bool]
#: ``appwindow.start`` and its test stand-ins; ``login`` is keyword-only in the real one.
StartWindow = Callable[..., tuple[str, str] | None]
OPENER_WAIT_S = 3.0  # an opener that is still running after this has found a browser


class OpenFailed(Exception):
    """Nothing was opened. ``url`` is the address with its one-time login code; ``app``: it was
    the app that did not come up (the reason is the message), else no browser could be started."""

    def __init__(self, reason: str, url: str, *, app: bool) -> None:
        super().__init__(reason)
        self.url = url
        self.app = app


class EditorNotFound(Exception):
    """No editor to run: none set, and none of the known ones on PATH."""


def _spawn(argv: list[str]) -> bool:
    """Run an opener; False when it exits with an error (``xdg-open`` finding no browser)."""
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **group_kwargs(detached=True),
    )
    try:
        return proc.wait(OPENER_WAIT_S) == 0
    except subprocess.TimeoutExpired:
        return True


def _system_open(target: str, which: Which, spawn: Spawn, platform: str) -> bool:
    """Start this system's own handler for *target* (a URL, a folder); False when it failed."""
    if platform.startswith("win"):
        os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
        return True
    opener = "open" if platform == "darwin" else "xdg-open"
    path = which(opener)
    return path is not None and spawn([path, target])


def open_target(
    target: Path | str,
    *,
    which: Which = shutil.which,
    spawn: Spawn = _spawn,
    platform: str = sys.platform,
) -> None:
    """Open a folder or a file with the system's own handler, as a browser is opened."""
    if not _system_open(str(target), which, spawn, platform):
        raise OpenFailed(f"nothing could open {target}", str(target), app=False)


def open_in_editor(
    root: Path,
    command: str,
    *,
    which: Which = shutil.which,
    spawn: Spawn = _spawn,
) -> str:
    """Run the editor on *root* as an argument list, never through a shell; the executable used."""
    found = userdirs.editor_path(command, which)
    if found is None:
        raise EditorNotFound(
            f"no editor found: set one in Settings ({command.strip() or 'code, zed, subl'})"
        )
    if not spawn([found, str(root)]):
        raise OpenFailed(f"{found} could not open {root}", str(root), app=False)
    return found


def open_url(
    url: str,
    app: bool = False,
    *,
    login: bool = False,
    which: Which = shutil.which,
    spawn: Spawn = _spawn,
    platform: str = sys.platform,
    window_available: Callable[[], bool] = appwindow.available,
    start_window: StartWindow = appwindow.start,
) -> str:
    """Open *url*; with *app* (the default way in): the chassis app (pywebview) if installed,
    else the default browser.

    ``login``: the app window issues its own code; on the browser path chassis puts the code in
    the URL it hands to the opener (20 s, ``BROWSER_CODE_TTL_S``), the shortest way that works.
    Returns what was used: ``"window"`` or ``"default"``. Raises ``OpenFailed``: the app did not
    come up (there is no fallback to the browser), or no browser could be started.
    An app that is only slow (no report within the wait) is left running and is not a failure.
    """
    if app and window_available():
        result = start_window(url, login=login)
        if result is not None and result[0] != "slow":
            raise OpenFailed(result[1], url, app=True)
        if result is not None:
            output.emit([("warn", "app", result[1])])
        return "window"
    target = url
    if login:
        target = appwindow.with_code(
            url, CodeStore(userdirs.state_dir()).issue(ttl_s=BROWSER_CODE_TTL_S)
        )
    if platform.startswith("win"):
        _system_open(target, which, spawn, platform)
        return "default"
    opened = _system_open(target, which, spawn, platform)
    if not opened:
        # Linux: webbrowser would pick a background browser such as ``gio``, which "succeeds"
        # at once and fails after chassis has said it opened the page.
        import webbrowser

        opened = platform == "darwin" and webbrowser.open(target)
    if not opened:
        raise OpenFailed("no browser could be opened here", target, app=False)
    return "default"


# -- desktop launcher (Linux) -----------------------------------------------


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
    exec_line = " ".join(_exec_quote(a) for a in (chassis, "open", "--app"))
    return (
        "[Desktop Entry]\nType=Application\nName=chassis\n"
        "Comment=Local workbench over agent CLIs with one shared project memory\n"
        f"Exec={exec_line}\nIcon={ICON_NAME}\nTerminal=false\nCategories=Development;\n"
        f"{DESKTOP_MARKER}\n"
    )


def desktop_install(chassis: str | None, ui_dir: Path | None = None) -> list[str]:
    """Write the launcher and its icons; returns the lines to print."""
    exe = chassis or shutil.which("chassis")
    if exe is None:
        raise FileNotFoundError("chassis is not on PATH: install it first (see the README)")
    home = data_home()
    entry = home / "applications" / DESKTOP_FILE
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(str(Path(exe).resolve())), encoding="utf-8")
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
        written.append("no UI build found: the launcher has no icon (run scripts/build-ui.sh)")
    return written


def desktop_uninstall(dry_run: bool = False) -> list[str]:
    """Remove the launcher and icons chassis wrote; a launcher not made by chassis stays.

    With *dry_run* only the files that would go are listed."""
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
