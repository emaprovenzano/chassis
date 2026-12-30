"""The chassis window: one pywebview window that hosts the UI.

It runs in its own process (``chassis window <url>``) because the GUI loop must own the main
thread and the server stays separate. ``pywebview`` is the optional extra ``app``; without it
nothing here is used (``open_url`` uses the default browser).
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from . import launchers
from .app import find_ui_dir
from .core import userdirs
from .core.auth import CodeStore
from .core.procs import group_kwargs, python_module

TITLE = "chassis"
DEFAULT_SIZE = (1280, 840)
MIN_SIZE = (640, 480)
STORAGE_DIR = "window"
#: The window's HTTP cache, a folder of its own next to the storage one: clearing it never touches
#: the login or the drafts, and ``chassis purge`` removes it with the state folder.
CACHE_DIR = "window-cache"
SIZE_FILE = "size.json"
ICON_FILE = "icons/icon-512.png"
WINDOWS_ICON_FILE = "icons/icon-192.png"
WINDOWS_APP_ID = "ai.chassis.app"
LOG_FILE = "window.log"  # what the window process printed, replaced at each start
READY_FILE = "ready"  # written by the window when its page has loaded
READY_WAIT_S = 20.0  # how long the launcher waits for it: a cold Qt engine start takes a while
OPENGL_HELP = "the app cannot use OpenGL on this display (missing system graphics libraries?)"
EXTRA_HELP = "the chassis app needs the 'app' extra: uv tool install 'chassis-ai[app]'"


def available() -> bool:
    """Whether ``pywebview`` can be imported (the ``app`` extra is installed)."""
    return importlib.util.find_spec("webview") is not None


def window_command(url: str, *, private: bool = False, login: bool = False) -> list[str]:
    """The argv that runs the window process for *url* (this interpreter, so same environment).

    ``private``: an extra window of a running one, with no storage of its own.
    ``login``: the window issues its own one-time code, so the URL never carries one.
    """
    flags = [*(["--private"] if private else []), *(["--login"] if login else [])]
    return python_module("chassis", "window", *flags, url)


def with_code(url: str, code: str) -> str:
    """*url* with the one-time login *code* added to its query string (the rest untouched)."""
    parts = urlsplit(url)
    query = [*parse_qsl(parts.query), ("code", code)]
    return parts._replace(query=urlencode(query)).geturl()


def spawn_process(argv: list[str]) -> None:
    subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=userdirs.neutral_dir(),
        **group_kwargs(detached=True),
    )


def failure_reason(log: Path) -> str:
    """Why the app process died, from its log ("" when there is none): the first line that names
    a shared object it could not load, else the OpenGL message, else the last error-looking line,
    else the last line."""
    try:
        lines = [x.strip() for x in log.read_text(encoding="utf-8", errors="replace").splitlines()]
    except OSError:
        return ""
    lines = [x for x in lines if x]
    for found in (
        [x for x in lines if ("ImportError" in x or "OSError" in x) and ".so" in x],
        [x for x in lines if OPENGL_HELP in x],
        [
            x
            for x in reversed(lines)
            if any(w in x for w in ("Error", "error", "Failed", "cannot", "Could not", "could not"))
        ],
        lines[::-1],
    ):
        if found:
            return found[0]
    return ""


def start(
    url: str,
    state_dir: Path | None = None,
    *,
    login: bool = False,
    wait_s: float = READY_WAIT_S,
    popen: Callable[..., Any] = subprocess.Popen,
) -> tuple[str, str] | None:
    """Start the app process on *url* and wait until its page has loaded.

    ``login``: the process issues its own code; the URL stays clean.
    Its output goes to ``window/window.log``. Returns None when the app is up, else ``(kind,
    text)``: ``"failed"`` (the process exited) or ``"slow"`` (it reported nothing within *wait_s*:
    left running, not a failure); the text ends with the reason from the log and the log path.
    """
    storage = userdirs.private_dir(storage_dir(state_dir))
    log, ready = storage / LOG_FILE, storage / READY_FILE
    ready.unlink(missing_ok=True)
    with log.open("wb") as out:
        proc = popen(
            window_command(url, login=login),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            **group_kwargs(detached=True),
        )
    deadline = time.monotonic() + wait_s
    while not ready.exists():
        code = proc.poll()
        if code is not None:
            kind, reason = "failed", f"the app process exited (code {code})"
            break
        if time.monotonic() >= deadline:
            kind, reason = (
                "slow",
                f"the app has not reported within {wait_s:g} s, it may still appear",
            )
            break
        time.sleep(0.1)
    else:
        return None
    last = failure_reason(log)
    return kind, f"{reason}{': ' + last if last else ''} (log: {log})"


def storage_dir(state_dir: Path | None = None) -> Path:
    """Where the window keeps its cookies and local storage (not private mode: the login lasts)."""
    return (state_dir or userdirs.state_dir()) / STORAGE_DIR


def cache_dir(state_dir: Path | None = None) -> Path:
    """Where the window keeps its HTTP cache (Qt would use ``~/.cache/<process>/QtWebEngine``)."""
    return (state_dir or userdirs.state_dir()) / CACHE_DIR


def is_local_url(url: str) -> bool:
    """Only http(s) pages of the local server are shown; anything else is not this window's job."""
    parts = urlsplit(url)
    local = ("127.0.0.1", "localhost", userdirs.UI_HOST)
    return parts.scheme in ("http", "https") and parts.hostname in local


def read_size(storage: Path) -> tuple[int, int]:
    """The last window size, else the default (a damaged or absurd file is ignored)."""
    try:
        data = json.loads((storage / SIZE_FILE).read_text(encoding="utf-8"))
        width, height = int(data["width"]), int(data["height"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_SIZE
    if width < MIN_SIZE[0] or height < MIN_SIZE[1] or width > 10_000 or height > 10_000:
        return DEFAULT_SIZE
    return width, height


def write_size(storage: Path, width: int, height: int) -> None:
    storage.mkdir(parents=True, exist_ok=True)
    (storage / SIZE_FILE).write_text(
        json.dumps({"width": int(width), "height": int(height)}) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def window_options(url: str, storage: Path) -> dict[str, object]:
    """The arguments of ``webview.create_window`` for *url* (pure: tested without a GUI)."""
    width, height = read_size(storage)
    return {
        "title": TITLE,
        "url": url,
        "width": width,
        "height": height,
        "min_size": MIN_SIZE,
        "text_select": True,
    }


def icon_path(storage: Path) -> str | None:
    """Path of the window's icon: a PNG on Linux and macOS, an ICO written into *storage* on
    Windows (pywebview's WinForms window only opens ICO files)."""
    ui = find_ui_dir()
    if ui is not None and sys.platform == "win32":
        png = ui / WINDOWS_ICON_FILE
        if not png.is_file():
            return None
        target = storage / launchers.WINDOWS_ICO
        try:
            data = launchers.ico_bytes(png.read_bytes())
            userdirs.private_dir(storage)
            target.write_bytes(data)
        except OSError:  # the icon must never keep the window from opening
            return None
        return str(target)
    icon = ui / ICON_FILE if ui is not None else None
    return str(icon) if icon is not None and icon.is_file() else None


def origin_of(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname or "", parts.port


class WindowApi:
    """What the page may ask of the window: ``window.pywebview.api.open_window(url)``.

    pywebview opens a ``window.open`` / ``target=_blank`` page in the system browser (or, with the
    setting off, in the same window), never in a second window. A second window of the same
    process makes the first one stop answering (two web profiles on one storage folder), so
    "Open in new window" starts another ``chassis window --private --login`` process that makes
    its own code. Nothing callable is kept on the instance: pywebview dispatches page calls by
    ``getattr`` without filtering ``_`` names, so a callable attribute would be reachable.
    """

    def __init__(self, url: str) -> None:
        self._origin = origin_of(url)

    def open_window(self, url: str) -> bool:
        """Open *url* in another chassis window; only pages of the same server are accepted."""
        if not is_local_url(url) or origin_of(url) != self._origin:
            return False
        parts = urlsplit(url)
        query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k != "code"])
        clean = parts._replace(query=query).geturl()
        spawn_process(window_command(clean, private=True, login=True))
        return True


#: The close dialog: the native dialog cannot rename its buttons: title and body only.
CLOSE_TEXTS = {
    "it": {
        "title": "Spegnere chassis?",
        "saved": "Le sessioni aperte vengono salvate in memoria prima di chiudere.",
        "working": 'La sessione "{title}" sta lavorando.',
        "forced": "Confermando verrà chiusa forzatamente.",
        "forced_many": "Confermando verranno chiuse forzatamente.",
    },
    "en": {
        "title": "Shut down chassis?",
        "saved": "Open sessions are saved to memory before closing.",
        "working": 'Session "{title}" is working.',
        "forced": "Confirming will close it forcibly.",
        "forced_many": "Confirming will close them forcibly.",
    },
}


def close_message(language: str, sessions: list[dict[str, str]]) -> tuple[str, str]:
    """Title and body of the close dialog; the working sessions are named."""
    texts = CLOSE_TEXTS.get(language, CLOSE_TEXTS["en"])
    if not sessions:
        return texts["title"], texts["saved"]
    lines = [texts["working"].format(title=s.get("title") or s.get("id", "")) for s in sessions]
    lines.append(texts["forced"] if len(sessions) == 1 else texts["forced_many"])
    return texts["title"], "\n".join(lines)


#: Asked of the page to open its stop dialog (``onWindowCloseRequest`` in PwaWindowService.ts
#: defines it); the page answers ``true`` when it is alive and shows the dialog.
CLOSE_REQUEST_JS = (
    "typeof window.chassisCloseRequest === 'function' && window.chassisCloseRequest()"
)
#: How long the page has to answer before the native dialog takes over (a hung page, not loaded).
CLOSE_ANSWER_S = 2.0


class CloseGuard:
    """Closing the window stops chassis, always asked.

    pywebview's ``closing`` handler returns ``False`` to keep the window open; it runs on the Qt
    GUI thread, which must stay free for the page to run JS, so the handler only starts a thread
    and returns. That thread asks the page to open its own stop dialog (the one of Settings ›
    Server); if the page does not answer within ``CLOSE_ANSWER_S`` the native dialog asks instead,
    so the window can always be closed. Whoever confirms, the stop is forced and the window stays
    up, showing the page's "shutting down" overlay, until the server is gone; then
    ``close_when_stopped`` closes it. No server: the guard lets the window close at once.
    """

    def __init__(
        self, window: Any, url: str, language: str, answer_s: float = CLOSE_ANSWER_S
    ) -> None:
        self._window = window
        self._port = origin_of(url)[2] or 80
        self._language = language
        self._answer_s = answer_s

    def __call__(self) -> bool:
        from .commands import (
            launcher,  # not at the top: launcher imports window, which imports this
        )

        sessions = launcher.working_sessions(self._port)
        if sessions is None:  # the server is not there: nothing to stop
            return True
        threading.Thread(target=self._ask, args=(sessions,), daemon=True).start()
        return False

    def _ask(self, sessions: list[dict[str, str]]) -> None:
        answered = threading.Event()

        def request() -> None:
            try:  # evaluate_js waits for the page: a hung page never returns, hence its own thread
                if self._window.evaluate_js(CLOSE_REQUEST_JS) is True:
                    answered.set()
            except Exception:  # noqa: BLE001 - no page to ask: the native dialog follows
                pass

        threading.Thread(target=request, daemon=True).start()
        if not answered.wait(self._answer_s):
            self._native(sessions)

    def _native(self, sessions: list[dict[str, str]]) -> None:
        from .commands import launcher

        title, body = close_message(self._language, sessions)
        if not self._window.create_confirmation_dialog(title, body):
            return
        if not launcher.stop_request(self._port):  # the stop did not start: do not trap the window
            self._window.destroy()


def close_when_stopped(window: Any, state_dir: Path, poll_s: float = 1.0) -> None:
    """Close *window* once the server it shows has stopped, whatever stopped it: ``chassis
    stop``, the close dialog, a crash. Runs on pywebview's worker thread until then."""
    from .window import listening_port  # not at the top: window imports this module

    seen = False
    while True:
        up = listening_port(state_dir) is not None
        if seen and not up:
            window.destroy()
            return
        seen = seen or up
        time.sleep(poll_s)


def name_app_in_windows() -> None:
    """Give the process its own app id on Windows, so the taskbar names and groups it as chassis;
    an error here must not keep the window from opening."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    except Exception:  # noqa: BLE001 - see above
        pass


def name_app_in_qt() -> None:
    """Give Qt the app's name and desktop file, so the dock matches the launcher (Linux).

    Without them Qt reports the process name (``python3``) as the app id, which no launcher
    matches; must run after ``opengl_works()``, whose local ``QApplication`` drops the name when
    it dies, and before pywebview creates its own.
    """
    if importlib.util.find_spec("qtpy") is None:
        return
    try:
        from qtpy.QtWidgets import QApplication  # type: ignore[import-not-found,unused-ignore]
    except ImportError:
        return
    QApplication.setApplicationName("chassis")
    QApplication.setDesktopFileName(Path(launchers.DESKTOP_FILE).stem)


def grant_clipboard_in_qt(storage: Path) -> None:
    """Let the page write the clipboard in the Qt window (Linux).

    QtWebEngine asks for the ``ClipboardReadWrite`` permission when the page copies text, and
    pywebview 6.2.1's handler answers with an int where PyQt6 wants the enum: the slot raises and
    Qt aborts the whole process. This handler grants the clipboard and denies everything else.

    pywebview's Qt module reads the storage folder when it is imported, which is here (before
    ``start``), so the folder is set first or the profile would go to ``~/.pywebview``.
    """
    if importlib.util.find_spec("qtpy") is None:
        return
    try:
        import webview  # type: ignore[import-not-found,unused-ignore]

        webview._state["storage_path"] = str(storage)  # noqa: SLF001 - read at the qt import
        from qtpy.QtWebEngineCore import QWebEnginePage  # type: ignore[import-not-found,unused-ignore]
        from webview.platforms import qt  # type: ignore[import-not-found,unused-ignore]
    except (ImportError, AttributeError):
        return
    page = getattr(getattr(qt, "BrowserView", None), "WebPage", None)
    if page is None:
        return
    policy = QWebEnginePage.PermissionPolicy

    def on_permission(self: Any, url: Any, feature: Any) -> None:
        wanted = feature == QWebEnginePage.Feature.ClipboardReadWrite
        self.setFeaturePermission(
            url,
            feature,
            policy.PermissionGrantedByUser if wanted else policy.PermissionDeniedByUser,
        )

    page.onFeaturePermissionRequested = on_permission


def cache_in_state_dir_in_qt(cache: Path) -> None:
    """Point the Qt window's HTTP cache at *cache* (Linux).

    pywebview sets the profile's storage folder but not its cache, so Qt's default would put it
    under ``~/.cache/<process name>``, outside every chassis folder: an update could keep showing
    the old page from it. The profile is given the folder just before its page exists.
    """
    if importlib.util.find_spec("qtpy") is None:
        return
    try:
        from webview.platforms import qt  # type: ignore[import-not-found,unused-ignore]
    except ImportError:
        return
    page = getattr(getattr(qt, "BrowserView", None), "WebPage", None)
    if page is None:
        return
    original = page.__init__

    def init(self: Any, parent: Any = None, profile: Any = None) -> None:
        if profile is not None:
            userdirs.private_dir(cache)
            profile.setCachePath(str(cache))
        original(self, parent, profile)

    page.__init__ = init


def save_download(download: Any, parent: Any, ask_path: Callable[[Any, str], str]) -> None:
    """Save a page download through a save dialog prefilled with the server's file name.

    Qt6 ``QWebEngineDownloadRequest`` (``suggestedFileName``, ``setDownloadDirectory``,
    ``setDownloadFileName``, ``accept``); cancelling the dialog starts no download. Never raises:
    a slot that raises aborts the whole process under PyQt.
    """
    try:
        name = str(download.suggestedFileName() or "download")
        chosen = ask_path(parent, str(Path.home() / name))
        if not chosen:
            download.cancel()
            return
        target = Path(chosen)
        download.setDownloadDirectory(str(target.parent))
        download.setDownloadFileName(target.name)
        download.accept()
    except Exception:  # noqa: BLE001 - see above
        with contextlib.suppress(Exception):
            download.cancel()


def save_downloads_in_qt() -> None:
    """Replace pywebview 6.2.1's download slot in the Qt window (Linux).

    It calls ``download.setPath()``, which Qt6 does not have: the slot raises and Qt aborts the
    process, so any download (the memory backup export included) killed chassis. Must run before
    the window is created: the slot is connected when ``BrowserView`` is built.
    """
    if importlib.util.find_spec("qtpy") is None:
        return
    try:
        from qtpy.QtWidgets import QFileDialog  # type: ignore[import-not-found,unused-ignore]
        from webview.platforms import qt  # type: ignore[import-not-found,unused-ignore]
    except (ImportError, AttributeError):
        return
    view = getattr(qt, "BrowserView", None)
    if view is None:
        return

    def ask(parent: Any, suggested: str) -> str:
        return str(QFileDialog.getSaveFileName(parent, "", suggested)[0])

    def on_download(self: Any, download: Any) -> None:
        save_download(download, self, ask)

    view.on_download_requested = on_download


def opengl_works() -> bool:
    """Whether Qt can create an OpenGL context here. ``loaded`` fires even when the display has no
    working OpenGL (a missing ``libwayland-egl``): the page is then never drawn."""
    try:
        from qtpy.QtGui import QOffscreenSurface, QOpenGLContext  # type: ignore[import-not-found,unused-ignore]
        from qtpy.QtWidgets import QApplication  # type: ignore[import-not-found,unused-ignore]
    except ImportError:
        return True
    app = QApplication.instance() or QApplication(sys.argv)  # a local: dies when this returns
    surface = QOffscreenSurface()
    surface.create()
    return bool(QOpenGLContext().create() and surface.isValid() and app is not None)


def run(
    url: str, state_dir: Path | None = None, *, private: bool = False, login: bool = False
) -> int:
    """Open the window on *url* and block until it is closed; the exit code of the command.

    ``private``: no storage (cookies and local data die with the window) and no size memory.
    ``login``: the process issues its own one-time code just before showing the page, so the
    code never travels in this process's arguments.
    """
    if not is_local_url(url):
        print(f"chassis window: not a local chassis URL: {url!r}", file=sys.stderr)
        return 2
    if any(key == "code" for key, _ in parse_qsl(urlsplit(url).query)):
        print("chassis window: the URL must not carry a login code", file=sys.stderr)
        return 2
    if not available():
        print(EXTRA_HELP, file=sys.stderr)
        return 1
    import webview  # type: ignore[import-not-found,unused-ignore]

    state_dir = state_dir or userdirs.state_dir()
    storage = storage_dir(state_dir)
    if not private:
        userdirs.private_dir(storage)
    grant_clipboard_in_qt(storage)
    if not private:
        cache_in_state_dir_in_qt(cache_dir(state_dir))
    save_downloads_in_qt()
    name_app_in_windows()
    # Linux: the Qt engine of the extra, not a GTK that happens to be installed (and no GTK probe).
    gui = "qt" if sys.platform.startswith("linux") and importlib.util.find_spec("qtpy") else None
    if gui == "qt":
        if not opengl_works():
            print(OPENGL_HELP, file=sys.stderr)
            return 1
        name_app_in_qt()
    clean = url
    if login:
        url = with_code(clean, CodeStore(state_dir).issue())
    window = webview.create_window(**window_options(url, storage), js_api=WindowApi(clean))

    def mark_ready() -> None:
        (storage / READY_FILE).write_text("ok\n", encoding="utf-8")

    def remember() -> None:
        write_size(storage, window.width, window.height)

    if not private:
        window.events.loaded += mark_ready
        window.events.closing += remember
        window.events.closing += CloseGuard(window, clean, userdirs.user_language())
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # other hosts: the system browser
    options: dict[str, Any] = {"private_mode": True}
    if not private:
        options = {"private_mode": False, "storage_path": str(storage)}
    webview.start(
        func=close_when_stopped,
        args=(window, state_dir),
        gui=gui,
        icon=icon_path(storage),
        **options,
    )
    return 0
