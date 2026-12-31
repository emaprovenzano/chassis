"""The window process: arguments and size memory; no GUI in tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

from chassis import appwindow, launchers
from chassis.cli import main
from chassis.commands.parser import build_parser
from chassis.core.auth import CodeStore


def test_the_command_runs_this_interpreter_on_the_url() -> None:
    assert appwindow.window_command("http://127.0.0.1:8765/?code=x") == [
        sys.executable, "-P", "-m", "chassis", "window", "http://127.0.0.1:8765/?code=x",
    ]  # fmt: skip


def test_the_window_command_is_hidden_and_takes_one_url() -> None:
    args = build_parser().parse_args(["window", "http://127.0.0.1:1/"])
    assert (args.command, args.url) == ("window", "http://127.0.0.1:1/")
    assert "window" not in build_parser().format_help()


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("http://127.0.0.1:8765/?code=x", True),
        ("http://localhost:1/", True),
        ("http://chassis.localhost:8765/?code=x", True),
        ("http://evil.localhost:8765/", False),
        ("http://chassis.localhost.evil.com/", False),
        ("https://example.com/", False),
        ("file:///etc/passwd", False),
        ("javascript:alert(1)", False),
    ],
)
def test_only_the_local_server_is_shown(url: str, ok: bool) -> None:
    assert appwindow.is_local_url(url) is ok


def test_a_foreign_url_is_refused_before_anything_starts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["window", "https://example.com/"]) == 2
    assert "not a local chassis URL" in capsys.readouterr().err


def test_without_the_extra_the_command_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(appwindow, "available", lambda: False)
    assert appwindow.run("http://127.0.0.1:1/") == 1
    assert "chassis-ai[app]" in capsys.readouterr().err


def test_the_size_is_remembered_and_a_bad_file_is_ignored(tmp_path: Path) -> None:
    assert appwindow.read_size(tmp_path) == appwindow.DEFAULT_SIZE
    appwindow.write_size(tmp_path, 1000, 700)
    assert appwindow.read_size(tmp_path) == (1000, 700)
    (tmp_path / appwindow.SIZE_FILE).write_text('{"width": 5, "height": 5}', encoding="utf-8")
    assert appwindow.read_size(tmp_path) == appwindow.DEFAULT_SIZE
    (tmp_path / appwindow.SIZE_FILE).write_text("{nope", encoding="utf-8")
    assert appwindow.read_size(tmp_path) == appwindow.DEFAULT_SIZE


def test_the_window_options_use_the_title_and_the_saved_size(tmp_path: Path) -> None:
    appwindow.write_size(tmp_path, 1111, 777)
    options = appwindow.window_options("http://127.0.0.1:1/", tmp_path)
    assert options["title"] == "chassis" and options["url"] == "http://127.0.0.1:1/"
    assert (options["width"], options["height"]) == (1111, 777)


def test_the_window_is_persistent_and_remembers_its_size(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With a fake ``webview`` module: storage in the state folder, not private, size saved."""
    started: dict[str, object] = {}

    class Hook:
        def __init__(self) -> None:
            self.handlers: list[object] = []

        def __iadd__(self, handler: object) -> Hook:
            self.handlers.append(handler)
            return self

    class Window:
        width, height = 900, 600
        events = SimpleNamespace(closing=Hook(), loaded=Hook())

    window = Window()
    fake = SimpleNamespace(
        create_window=lambda **kw: started.update(window=kw) or window,
        start=lambda **kw: started.update(start=kw),
        settings={},
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(appwindow, "available", lambda: True)

    assert appwindow.run("http://127.0.0.1:1/", tmp_path) == 0

    assert started["window"]["url"] == "http://127.0.0.1:1/"  # type: ignore[index]
    start = started["start"]
    assert start["private_mode"] is False  # type: ignore[index]
    assert start["storage_path"] == str(tmp_path / "window")  # type: ignore[index]
    window.events.closing.handlers[0]()  # type: ignore[operator]
    assert appwindow.read_size(tmp_path / "window") == (900, 600)
    assert isinstance(window.events.closing.handlers[1], appwindow.CloseGuard)
    window.events.loaded.handlers[0]()  # type: ignore[operator]
    assert (tmp_path / "window" / appwindow.READY_FILE).is_file()


def test_a_second_window_is_another_private_process_that_makes_its_own_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawned: list[list[str]] = []
    monkeypatch.setattr(appwindow, "spawn_process", spawned.append)
    api = appwindow.WindowApi("http://127.0.0.1:8765/")

    assert api.open_window("http://127.0.0.1:8765/p/a?solo=1") is True
    argv = spawned[0]
    assert argv[:7] == [sys.executable, "-P", "-m", "chassis", "window", "--private", "--login"]
    opened = urlsplit(argv[7])
    query = dict(parse_qsl(opened.query))
    assert (opened.path, query["solo"]) == ("/p/a", "1")
    assert "code" not in query  # the new process makes its own code
    assert all("code=" not in arg for arg in argv)
    for refused in (
        "http://127.0.0.1:9999/p/a",  # another port
        "http://localhost:8765/p/a",  # another host name: another cookie jar
        "https://example.com/",
        "file:///etc/passwd",
    ):
        assert api.open_window(refused) is False
    assert len(spawned) == 1


def test_the_api_exposes_only_open_window(tmp_path: Path) -> None:
    api = appwindow.WindowApi("http://127.0.0.1:1/")
    assert [n for n in dir(api) if not n.startswith("_")] == ["open_window"]


def test_icon_path_on_windows_writes_the_ico_from_the_192_png(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ui = tmp_path / "ui"
    (ui / "icons").mkdir(parents=True)
    png = ui / "icons" / "icon-192.png"
    png.write_bytes(b"fake png")
    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: ui)
    monkeypatch.setattr(appwindow.sys, "platform", "win32")
    storage = tmp_path / "window"

    icon = appwindow.icon_path(storage)

    assert icon == str(storage / launchers.WINDOWS_ICO)
    assert Path(icon).read_bytes() == launchers.ico_bytes(b"fake png")


def test_icon_path_on_windows_is_none_when_the_png_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ui = tmp_path / "ui"
    (ui / "icons").mkdir(parents=True)
    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: ui)
    monkeypatch.setattr(appwindow.sys, "platform", "win32")
    storage = tmp_path / "window"

    assert appwindow.icon_path(storage) is None
    assert not storage.exists()

    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: None)
    assert appwindow.icon_path(storage) is None


def test_icon_path_on_windows_is_none_when_the_ico_cannot_be_written(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ui = tmp_path / "ui"
    (ui / "icons").mkdir(parents=True)
    (ui / "icons" / "icon-192.png").write_bytes(b"fake png")
    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: ui)
    monkeypatch.setattr(appwindow.sys, "platform", "win32")
    storage = tmp_path / "not-a-folder"
    storage.write_text("a file", encoding="utf-8")

    assert appwindow.icon_path(storage) is None


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_icon_path_elsewhere_stays_the_512_png(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str
) -> None:
    ui = tmp_path / "ui"
    (ui / "icons").mkdir(parents=True)
    (ui / "icons" / "icon-192.png").write_bytes(b"fake png")
    (ui / "icons" / "icon-512.png").write_bytes(b"fake png")
    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: ui)
    monkeypatch.setattr(appwindow.sys, "platform", platform)
    storage = tmp_path / "window"

    assert appwindow.icon_path(storage) == str(ui / appwindow.ICON_FILE)
    assert not storage.exists()


def test_the_windows_app_id_is_set_on_win32(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=calls.append)
    monkeypatch.setitem(
        sys.modules, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=shell32))
    )
    monkeypatch.setattr(appwindow.sys, "platform", "win32")

    appwindow.name_app_in_windows()

    assert calls == ["ai.chassis.app"] == [appwindow.WINDOWS_APP_ID]


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_the_windows_app_id_is_not_set_elsewhere(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    calls: list[str] = []
    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=calls.append)
    monkeypatch.setitem(
        sys.modules, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=shell32))
    )
    monkeypatch.setattr(appwindow.sys, "platform", platform)

    appwindow.name_app_in_windows()

    assert calls == []


def test_a_failing_windows_app_id_does_not_stop_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(app_id: str) -> None:
        raise OSError("no shell")

    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=boom)
    monkeypatch.setitem(
        sys.modules, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=shell32))
    )
    monkeypatch.setattr(appwindow.sys, "platform", "win32")

    appwindow.name_app_in_windows()  # no raise


def test_the_window_app_id_is_set_before_the_window_is_created(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []
    shell32 = SimpleNamespace(
        SetCurrentProcessExplicitAppUserModelID=lambda app_id: calls.append("appid")
    )
    monkeypatch.setitem(
        sys.modules, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=shell32))
    )
    monkeypatch.setitem(
        sys.modules,
        "webview",
        SimpleNamespace(
            create_window=lambda **kw: calls.append("create") or SimpleNamespace(width=1, height=1),
            start=lambda **kw: None,
            settings={},
        ),
    )
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)
    monkeypatch.setattr(appwindow, "icon_path", lambda storage: None)
    monkeypatch.setattr(appwindow.sys, "platform", "win32")

    assert appwindow.run("http://127.0.0.1:1/", tmp_path, private=True) == 0

    assert calls == ["appid", "create"]


@pytest.mark.skipif(sys.platform != "win32", reason="System.Drawing is Windows-only")
def test_powershell_opens_the_generated_ico_and_not_the_png(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The icons' source folder: the built UI is not in a checkout.
    ui = Path(__file__).parents[2] / "frontend" / "public"
    monkeypatch.setattr(appwindow, "find_ui_dir", lambda: ui)
    icon = appwindow.icon_path(tmp_path)
    assert icon is not None
    png = ui / "icons" / "icon-192.png"
    assert png.is_file()
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "Add-Type -AssemblyName System.Drawing\n"
        "$icon = New-Object -TypeName System.Drawing.Icon -ArgumentList $env:CHASSIS_ICON\n"
        "$icon.Dispose()\n"
    )
    exe = shutil.which("powershell") or shutil.which("pwsh") or "powershell"

    def loads(path: Path) -> int:
        env = {**os.environ, "CHASSIS_ICON": str(path)}
        done = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-Command", script],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode

    assert loads(Path(icon)) == 0
    assert loads(png) != 0


def test_the_window_gets_the_api_and_keeps_external_links_in_the_browser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    class Events:
        def __init__(self) -> None:
            self.closing = self.loaded = self

        def __iadd__(self, handler: object) -> Events:
            return self

    fake = SimpleNamespace(
        create_window=lambda **kw: seen.update(kw) or SimpleNamespace(events=Events()),
        start=lambda **kw: None,
        settings={},
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)

    assert appwindow.run("http://127.0.0.1:1/", tmp_path) == 0

    assert isinstance(seen["js_api"], appwindow.WindowApi)
    assert fake.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is True
    assert fake.settings["ALLOW_DOWNLOADS"] is True


def test_name_app_in_qt_sets_the_app_name_and_the_desktop_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    class QApplication:
        @staticmethod
        def setApplicationName(name: str) -> None:  # noqa: N802 - Qt's name
            calls.append(("name", name))

        @staticmethod
        def setDesktopFileName(name: str) -> None:  # noqa: N802 - Qt's name
            calls.append(("desktop", name))

    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(sys.modules, "qtpy", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "qtpy.QtWidgets", SimpleNamespace(QApplication=QApplication))

    appwindow.name_app_in_qt()

    assert calls == [("name", "chassis"), ("desktop", Path(launchers.DESKTOP_FILE).stem)]


def test_name_app_in_qt_does_nothing_without_qt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: None)
    appwindow.name_app_in_qt()  # no raise


def test_the_app_name_is_set_after_opengl_works_before_webview_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class QApplication:
        app_name: str | None = None
        desktop_name: str | None = None

        @staticmethod
        def setApplicationName(name: str) -> None:  # noqa: N802 - Qt's name
            QApplication.app_name = name

        @staticmethod
        def setDesktopFileName(name: str) -> None:  # noqa: N802 - Qt's name
            QApplication.desktop_name = name

    def opengl() -> bool:
        # the local QApplication dies at the end of opengl_works: Qt drops the name
        QApplication.app_name = QApplication.desktop_name = None
        return True

    seen: list[str | None] = []
    fake = SimpleNamespace(
        create_window=lambda **kw: SimpleNamespace(width=1, height=1),
        start=lambda **kw: seen.append(QApplication.desktop_name),
        settings={},
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)
    monkeypatch.setattr(appwindow, "icon_path", lambda storage: None)
    monkeypatch.setattr(appwindow.sys, "platform", "linux")
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(sys.modules, "qtpy", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "qtpy.QtWidgets", SimpleNamespace(QApplication=QApplication))
    monkeypatch.setattr(appwindow, "opengl_works", opengl)

    assert appwindow.run("http://127.0.0.1:1/", tmp_path, private=True) == 0

    assert seen == [Path(launchers.DESKTOP_FILE).stem]


def test_the_qt_permission_handler_grants_the_clipboard_and_denies_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pywebview's own handler passes an int and aborts under PyQt6; ours uses the enum."""
    import enum

    class Feature(enum.Enum):
        ClipboardReadWrite = 1
        Notifications = 2

    class Policy(enum.Enum):
        PermissionGrantedByUser = 1
        PermissionDeniedByUser = 2

    engine_page = SimpleNamespace(Feature=Feature, PermissionPolicy=Policy)
    web_page = type("WebPage", (), {})
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(
        sys.modules, "qtpy.QtWebEngineCore", SimpleNamespace(QWebEnginePage=engine_page)
    )
    monkeypatch.setitem(sys.modules, "qtpy", SimpleNamespace())
    monkeypatch.setitem(
        sys.modules,
        "webview.platforms.qt",
        SimpleNamespace(BrowserView=SimpleNamespace(WebPage=web_page)),
    )
    monkeypatch.setitem(
        sys.modules, "webview.platforms", SimpleNamespace(qt=sys.modules["webview.platforms.qt"])
    )
    state: dict[str, object] = {}
    monkeypatch.setitem(
        sys.modules,
        "webview",
        SimpleNamespace(platforms=sys.modules["webview.platforms"], _state=state),
    )

    appwindow.grant_clipboard_in_qt(Path("/store"))
    assert state["storage_path"] == str(Path("/store"))

    answers: list[tuple[object, object, object]] = []
    page = SimpleNamespace(setFeaturePermission=lambda *a: answers.append(a))
    web_page.onFeaturePermissionRequested(page, "u", Feature.ClipboardReadWrite)
    web_page.onFeaturePermissionRequested(page, "u", Feature.Notifications)
    assert answers == [
        ("u", Feature.ClipboardReadWrite, Policy.PermissionGrantedByUser),
        ("u", Feature.Notifications, Policy.PermissionDeniedByUser),
    ]


def test_the_command_for_an_extra_window_is_private() -> None:
    assert appwindow.window_command("http://127.0.0.1:1/", private=True) == [
        sys.executable, "-P", "-m", "chassis", "window", "--private", "http://127.0.0.1:1/",
    ]  # fmt: skip
    args = build_parser().parse_args(["window", "--private", "http://127.0.0.1:1/"])
    assert args.private is True


def test_a_logging_in_window_carries_no_code_in_its_arguments() -> None:
    argv = appwindow.window_command("http://127.0.0.1:8765/", login=True)
    assert "--login" in argv
    assert all("code=" not in arg for arg in argv)
    args = build_parser().parse_args(["window", "--login", "http://127.0.0.1:1/"])
    assert args.login is True


def test_with_code_keeps_the_other_query_parameters() -> None:
    url = appwindow.with_code("http://127.0.0.1:8765/p/a?x=1", "abc")
    parts = urlsplit(url)
    assert parts.path == "/p/a"
    assert dict(parse_qsl(parts.query)) == {"x": "1", "code": "abc"}


def test_the_window_process_refuses_a_url_that_already_carries_a_code(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert appwindow.run("http://127.0.0.1:1/?code=abc") == 2
    assert "must not carry a login code" in capsys.readouterr().err


def test_the_window_process_issues_its_code_in_the_page_not_in_the_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    class Events:
        def __init__(self) -> None:
            self.closing = self.loaded = self

        def __iadd__(self, handler: object) -> Events:
            return self

    fake = SimpleNamespace(
        create_window=lambda **kw: (
            seen.update(kw) or SimpleNamespace(events=Events(), width=1, height=1)
        ),
        start=lambda **kw: None,
        settings={},
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)
    monkeypatch.setattr(appwindow.sys, "platform", "darwin")  # no Qt probe

    assert appwindow.run("http://127.0.0.1:1/", tmp_path, login=True) == 0

    page = urlsplit(str(seen["url"]))
    code = dict(parse_qsl(page.query))["code"]
    assert CodeStore(tmp_path).redeem(code) is True
    api = seen["js_api"]
    assert isinstance(api, appwindow.WindowApi)
    assert appwindow.origin_of(str(seen["url"])) == ("http", "127.0.0.1", 1)


def test_the_api_keeps_no_callable_of_its_own() -> None:
    api = appwindow.WindowApi("http://127.0.0.1:1/")
    assert [name for name in vars(api) if callable(getattr(api, name))] == []


def test_a_private_window_keeps_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    started: dict[str, object] = {}

    class Events:
        def __iadd__(self, handler: object) -> Events:
            raise AssertionError("a private window does not remember its size")

    fake = SimpleNamespace(
        create_window=lambda **kw: SimpleNamespace(events=SimpleNamespace(closing=Events())),
        start=lambda **kw: started.update(kw),
        settings={},
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)
    monkeypatch.setattr(appwindow, "icon_path", lambda storage: None)

    assert appwindow.run("http://127.0.0.1:1/", tmp_path, private=True) == 0

    assert started["private_mode"] is True and "storage_path" not in started
    assert not (tmp_path / "window").exists()


def test_the_storage_folder_is_set_before_the_qt_module_is_imported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pywebview's qt module reads ``_state["storage_path"]`` when it is imported; too late and the
    profile goes to ``~/.pywebview``. Importing the real module needs a GUI stack, so the import
    is observed: ``from webview.platforms import qt`` looks ``qt`` up on the package."""
    state: dict[str, object] = {}
    seen: list[object] = []

    class Platforms(types.ModuleType):
        def __getattr__(self, name: str) -> object:
            if name != "qt":
                raise AttributeError(name)
            seen.append(state.get("storage_path"))  # what the qt module would read
            return SimpleNamespace(BrowserView=SimpleNamespace(WebPage=type("WebPage", (), {})))

    platforms = Platforms("webview.platforms")
    webview = types.ModuleType("webview")
    webview._state = state  # type: ignore[attr-defined]
    webview.platforms = platforms  # type: ignore[attr-defined]
    engine = SimpleNamespace(
        Feature=SimpleNamespace(ClipboardReadWrite=1),
        PermissionPolicy=SimpleNamespace(PermissionGrantedByUser=1, PermissionDeniedByUser=2),
    )
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtWebEngineCore", SimpleNamespace(QWebEnginePage=engine))

    appwindow.grant_clipboard_in_qt(Path("/store"))

    assert seen == [str(Path("/store"))]


class _Dialog:
    """A fake window: what the page answers to the close request, and the native dialog."""

    def __init__(self, answer: bool, page: object = True) -> None:
        self.answer, self.page = answer, page
        self.asked, self.scripts, self.destroyed = [], [], False
        self.native = threading.Event()

    def evaluate_js(self, script: str) -> object:
        self.scripts.append(script)
        if self.page == "hang":  # a page that never answers
            threading.Event().wait(5)
        return self.page

    def create_confirmation_dialog(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        self.native.set()
        return self.answer

    def destroy(self) -> None:
        self.destroyed = True


def _guard(
    monkeypatch: pytest.MonkeyPatch, window: _Dialog, sessions, stopped, *, started: bool = True
):
    from chassis.commands import launcher

    monkeypatch.setattr(launcher, "working_sessions", lambda _port: sessions)
    monkeypatch.setattr(launcher, "stop_request", lambda _port: stopped.append(True) or started)
    return appwindow.CloseGuard(window, "http://127.0.0.1:8765/", "it", answer_s=0.3)


def test_the_close_dialog_says_what_is_saved_or_what_is_working() -> None:
    title, body = appwindow.close_message("it", [])
    assert title == "Spegnere chassis?" and "salvate in memoria" in body
    working = [{"id": "S-1", "title": "Fix it", "project": "p"}]
    title, body = appwindow.close_message("it", working)
    assert 'La sessione "Fix it" sta lavorando.' in body and "forzatamente" in body
    assert appwindow.close_message("en", [])[0] == "Shut down chassis?"
    assert appwindow.close_message("fr", [])[0] == "Shut down chassis?"  # unknown: English


def test_closing_asks_the_page_and_never_blocks_the_gui_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, stopped = _Dialog(True, page="hang"), []
    guard = _guard(monkeypatch, window, [], stopped)
    started = time.monotonic()
    assert guard() is False  # the window stays; the handler returned before the page answered
    assert time.monotonic() - started < 0.2
    assert window.native.wait(2)  # the page never answered: the native dialog is the fallback
    assert window.scripts == [appwindow.CLOSE_REQUEST_JS]


def test_a_page_that_answers_shows_its_own_dialog_and_no_native_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, stopped = _Dialog(True, page=True), []
    guard = _guard(monkeypatch, window, [], stopped)
    assert guard() is False
    time.sleep(0.6)  # past the answer time
    assert window.scripts == [appwindow.CLOSE_REQUEST_JS]
    assert window.asked == [] and stopped == []  # the page stops the server itself


def test_a_page_that_is_not_ready_falls_back_to_the_native_dialog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, stopped = _Dialog(False, page=False), []  # no hook in the page: it answers false
    guard = _guard(monkeypatch, window, [], stopped)
    assert guard() is False
    assert window.native.wait(2) and stopped == []  # cancelled: nothing stops, window stays
    assert not window.destroyed


def test_confirming_the_native_fallback_forces_the_stop_and_keeps_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, stopped = _Dialog(True, page=False), []
    working = [{"id": "S-1", "title": "Fix it", "project": "p"}]
    guard = _guard(monkeypatch, window, working, stopped)
    assert guard() is False
    assert window.native.wait(2)
    time.sleep(0.1)
    assert stopped == [True] and "Fix it" in window.asked[0][1]
    assert not window.destroyed  # the server stops first, then the watcher closes it


def test_a_stop_that_does_not_start_does_not_trap_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, stopped = _Dialog(True, page=False), []
    guard = _guard(monkeypatch, window, [], stopped, started=False)
    guard()
    assert window.native.wait(2)
    time.sleep(0.1)
    assert window.destroyed


def test_the_window_closes_itself_once_its_server_has_stopped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``chassis stop`` (or anything else) stops the server: the window goes with it."""
    from chassis import window as window_module

    states = iter([None, 8765, 8765, None])  # not up yet, up, up, gone
    monkeypatch.setattr(window_module, "listening_port", lambda _state: next(states))
    window = _Dialog(True)
    appwindow.close_when_stopped(window, tmp_path, poll_s=0)
    assert window.destroyed and window.asked == []


def test_a_server_that_is_not_there_does_not_block_the_close(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    window = _Dialog(True)
    guard = _guard(monkeypatch, window, None, [])
    assert guard() is True and window.asked == [] and window.scripts == []


class _Download:
    """A fake Qt6 ``QWebEngineDownloadRequest``: it records what is asked of it."""

    def __init__(
        self, name: str = "x_chassis_mem_20261119-0900.bundle", boom: bool = False
    ) -> None:
        self.name, self.boom, self.calls = name, boom, []

    def suggestedFileName(self) -> str:  # noqa: N802
        return self.name

    def setDownloadDirectory(self, path: str) -> None:  # noqa: N802
        self.calls.append(("dir", path))

    def setDownloadFileName(self, name: str) -> None:  # noqa: N802
        self.calls.append(("name", name))

    def accept(self) -> None:
        if self.boom:
            raise RuntimeError("qt")
        self.calls.append(("accept",))

    def cancel(self) -> None:
        self.calls.append(("cancel",))


def test_a_download_is_saved_where_the_user_chose_with_the_suggested_name() -> None:
    download, asked = _Download(), []

    def ask(parent: object, suggested: str) -> str:
        asked.append(suggested)
        return "/data/out/mine.bundle"

    appwindow.save_download(download, "parent", ask)

    assert asked[0].endswith("x_chassis_mem_20261119-0900.bundle")
    assert download.calls == [
        ("dir", str(Path("/data/out"))),
        ("name", "mine.bundle"),
        ("accept",),
    ]


def test_cancelling_the_save_dialog_downloads_nothing() -> None:
    download = _Download()
    appwindow.save_download(download, None, lambda parent, suggested: "")
    assert download.calls == [("cancel",)]


def test_the_download_handler_never_raises() -> None:
    download = _Download(boom=True)
    appwindow.save_download(download, None, lambda parent, suggested: "/a/b.bundle")  # no raise
    assert download.calls[-1] == ("cancel",)


def test_the_qt_download_slot_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    view = type("BrowserView", (), {})
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(
        sys.modules,
        "qtpy.QtWidgets",
        SimpleNamespace(
            QFileDialog=SimpleNamespace(getSaveFileName=lambda *a: ("/a/b.bundle", ""))
        ),
    )
    monkeypatch.setitem(sys.modules, "qtpy", SimpleNamespace())
    qt = SimpleNamespace(BrowserView=view)
    monkeypatch.setitem(sys.modules, "webview.platforms.qt", qt)
    monkeypatch.setitem(sys.modules, "webview.platforms", SimpleNamespace(qt=qt))
    monkeypatch.setitem(
        sys.modules, "webview", SimpleNamespace(platforms=sys.modules["webview.platforms"])
    )

    appwindow.save_downloads_in_qt()

    download = _Download()
    view().on_download_requested(download)  # type: ignore[attr-defined]
    assert download.calls == [("dir", str(Path("/a"))), ("name", "b.bundle"), ("accept",)]


class FakeProc:
    def __init__(self, exits_with: int | None = None) -> None:
        self.exits_with = exits_with
        self.terminated = False

    def poll(self) -> int | None:
        return self.exits_with

    def terminate(self) -> None:
        self.terminated = True


def fake_popen(proc: FakeProc, state: Path, *, log: str = "", ready: bool = False):  # noqa: ANN202
    def popen(argv: list[str], **kwargs: Any) -> FakeProc:
        kwargs["stdout"].write(log.encode())
        kwargs["stdout"].flush()
        if ready:
            (appwindow.storage_dir(state) / appwindow.READY_FILE).write_text("ok\n")
        return proc

    return popen


def test_start_returns_none_when_the_window_reports_its_page(tmp_path: Path) -> None:
    (appwindow.storage_dir(tmp_path)).mkdir(parents=True)
    (appwindow.storage_dir(tmp_path) / appwindow.READY_FILE).write_text("stale\n")  # cleared first
    proc = FakeProc()
    assert (
        appwindow.start(
            "http://127.0.0.1:1/", tmp_path, popen=fake_popen(proc, tmp_path, ready=True)
        )
        is None
    )
    assert not proc.terminated


def test_start_reports_a_process_that_exits_with_the_last_log_line(tmp_path: Path) -> None:
    log = "Traceback\nImportError: libGL.so.1: cannot open shared object file\n\n"
    failure = appwindow.start(
        "http://127.0.0.1:1/", tmp_path, popen=fake_popen(FakeProc(exits_with=1), tmp_path, log=log)
    )
    assert failure is not None and failure[0] == "failed"
    assert "exited (code 1)" in failure[1] and "ImportError: libGL.so.1" in failure[1]
    assert str(appwindow.storage_dir(tmp_path) / appwindow.LOG_FILE) in failure[1]


def test_start_leaves_a_slow_window_running(tmp_path: Path) -> None:
    proc = FakeProc()
    failure = appwindow.start(
        "http://127.0.0.1:1/",
        tmp_path,
        wait_s=0.3,
        popen=fake_popen(proc, tmp_path, log="QRhiGles2: Failed\n"),
    )
    assert failure is not None and failure[0] == "slow"
    assert "has not reported" in failure[1] and "QRhiGles2" in failure[1]
    assert not proc.terminated


def test_the_reason_is_the_shared_object_line_then_opengl_then_the_last_error(
    tmp_path: Path,
) -> None:
    log = tmp_path / "w.log"
    log.write_text(
        "Traceback\nImportError: libxkbcommon.so.0: cannot open shared object file\n"
        "ImportError: You must have either QT or GTK\n",
        encoding="utf-8",
    )
    assert appwindow.failure_reason(log) == (
        "ImportError: libxkbcommon.so.0: cannot open shared object file"
    )
    log.write_text(f"noise\n{appwindow.OPENGL_HELP}\nQFoo: Failed later\n", encoding="utf-8")
    assert appwindow.failure_reason(log) == appwindow.OPENGL_HELP
    log.write_text("QQuickWidget: Failed to get a QRhi\nnoise after\n\n", encoding="utf-8")
    assert appwindow.failure_reason(log) == "QQuickWidget: Failed to get a QRhi"
    log.write_text("one\ntwo\n", encoding="utf-8")
    assert appwindow.failure_reason(log) == "two"
    assert appwindow.failure_reason(tmp_path / "missing.log") == ""


def test_a_display_without_opengl_ends_the_window_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace())
    monkeypatch.setattr(appwindow, "available", lambda: True)
    monkeypatch.setattr(appwindow, "grant_clipboard_in_qt", lambda storage: None)
    monkeypatch.setattr(appwindow, "save_downloads_in_qt", lambda: None)
    monkeypatch.setattr(appwindow.sys, "platform", "linux")
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(appwindow, "opengl_works", lambda: False)
    assert appwindow.run("http://127.0.0.1:1/", tmp_path) == 1
    assert "cannot use OpenGL" in capsys.readouterr().err


def test_the_qt_window_keeps_its_http_cache_in_the_state_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The profile gets the cache folder before its page exists; Qt's default is outside chassis."""
    created: list[object] = []

    class WebPage:
        def __init__(self, parent: object = None, profile: object = None) -> None:
            created.append(profile)

    class Profile:
        def __init__(self) -> None:
            self.path: str | None = None

        def setCachePath(self, path: str) -> None:  # noqa: N802 - Qt's name
            self.path = path
            assert not created  # set before the page is built

    platforms = types.ModuleType("webview.platforms")
    platforms.qt = SimpleNamespace(BrowserView=SimpleNamespace(WebPage=WebPage))  # type: ignore[attr-defined]
    monkeypatch.setattr(appwindow.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)

    cache = appwindow.cache_dir(tmp_path)
    assert cache == tmp_path / "window-cache" and cache != appwindow.storage_dir(tmp_path)
    appwindow.cache_in_state_dir_in_qt(cache)
    profile = Profile()
    WebPage(None, profile)
    assert profile.path == str(cache) and cache.is_dir()
