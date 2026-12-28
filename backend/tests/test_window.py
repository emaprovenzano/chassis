"""Server file, `chassis open [--app]` and the desktop launcher."""

from __future__ import annotations

import errno
import json
import os
import socket
from pathlib import Path

import pytest

from chassis import cli, window
from chassis.commands import server as server_cmd
from chassis.core import userdirs
from identity import KEY, proving_server


@pytest.fixture(autouse=True)
def xdg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    return data


def _which(*present: str):  # noqa: ANN202
    return lambda name: f"/usr/bin/{name}" if name in present else None


def _opener(calls: list[list[str]], ok: bool = True):  # noqa: ANN202
    def spawn(argv: list[str]) -> bool:
        calls.append(argv)
        return ok

    return spawn


def test_open_app_falls_back_to_the_default_browser() -> None:
    calls: list[list[str]] = []
    used = window.open_url(
        "http://x/", True, which=_which("xdg-open", "chromium"), spawn=_opener(calls),
        platform="linux", window_available=lambda: False,
    )  # fmt: skip
    assert used == "default" and calls == [["/usr/bin/xdg-open", "http://x/"]]
    calls.clear()
    window.open_url("http://x/", False, which=_which("open", "chromium"), spawn=_opener(calls),
                    platform="darwin", window_available=lambda: True)  # fmt: skip
    assert calls == [["/usr/bin/open", "http://x/"]]


def test_server_file_roundtrip_and_liveness(tmp_path: Path) -> None:
    state = tmp_path / ".chassis"
    assert window.running_port(state) is None
    with proving_server() as port:
        window.write_server_file(state, port, key=KEY)
        assert window.running_port(state) == port
        window.remove_server_file(state)
        assert window.running_port(state) is None


def test_another_program_on_the_port_is_not_the_server(tmp_path: Path) -> None:
    """A crash leaves ``server.json``; its port and process id may be someone else's by now."""
    state = tmp_path / ".chassis"
    with proving_server() as port:
        window.write_server_file(state, port, key="the key of the server that crashed")
        assert window.listening_port(state) == port
        assert window.running_port(state) is None
        window.write_server_file(state, port)  # a file without a key proves nothing
        assert window.running_port(state) is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_the_server_file_and_its_folder_are_private(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir(mode=0o755)
    window.write_server_file(state, 8765, key=KEY)
    assert state.stat().st_mode & 0o777 == 0o700
    assert (state / window.SERVER_FILE).stat().st_mode & 0o777 == 0o600


def test_stale_server_file_is_not_a_running_instance(tmp_path: Path) -> None:
    state = tmp_path / ".chassis"
    listener = socket.socket()
    listener.bind((window.HOST, 0))
    port = listener.getsockname()[1]
    listener.close()  # nothing listens any more
    window.write_server_file(state, port)
    assert window.running_port(state) is None
    (state / window.SERVER_FILE).write_text(
        '{"port": 1, "pid": 99999999}', encoding="utf-8", newline="\n"
    )
    assert window.running_port(state) is None
    window.remove_server_file(state)  # another pid owns the file: it stays
    assert (state / window.SERVER_FILE).exists()


def _project(base: Path) -> Path:
    root = base / "proj"
    (root / "p-notes").mkdir(parents=True)
    (root / "p-notes" / "chassis.toml").write_text('name = "p"\n', encoding="utf-8", newline="\n")
    return root


def test_cli_open_without_a_running_instance(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["open"]) == cli.EXIT_NOT_RUNNING
    assert "not running" in capsys.readouterr().out


def test_serve_writes_the_server_file_and_removes_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # serve leaves the folder it was started from; put it back after
    seen: list[dict] = []
    state = userdirs.state_dir()

    def fake_serve(app, sock, log_level) -> None:  # noqa: ANN001
        seen.append(json.loads((state / window.SERVER_FILE).read_text(encoding="utf-8")))

    monkeypatch.setattr(server_cmd, "_serve", fake_serve)
    assert cli.main(["serve", "--port", "0"]) == 0
    assert seen[0]["pid"] == os.getpid() and len(seen[0]["key"]) == 64
    assert Path.cwd() == userdirs.neutral_dir().resolve()
    assert not (state / window.SERVER_FILE).exists()


def test_the_server_listens_on_both_loopbacks_and_nowhere_else() -> None:
    socks = server_cmd._bind(0)  # noqa: SLF001
    try:
        names = [s.getsockname()[0] for s in socks]
        assert names[0] == "127.0.0.1"
        assert names[1:] in ([], ["::1"])
        assert len({s.getsockname()[1] for s in socks}) == 1  # one port for both
        if len(socks) == 2:
            with socket.create_connection(("::1", socks[0].getsockname()[1]), timeout=2):
                pass
    finally:
        for sock in socks:
            sock.close()


def test_without_ipv6_the_server_starts_on_127_0_0_1_alone(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real = server_cmd._listen  # noqa: SLF001

    def listen(family, address, port):  # noqa: ANN001, ANN202
        if family == socket.AF_INET6:
            raise OSError(errno.EAFNOSUPPORT, "Address family not supported by protocol")
        return real(family, address, port)

    monkeypatch.setattr(server_cmd, "_listen", listen)
    with caplog.at_level("WARNING"):
        socks = server_cmd._bind(0)  # noqa: SLF001
    try:
        assert [s.getsockname()[0] for s in socks] == ["127.0.0.1"]
        assert "Address family not supported" in caplog.text and "127.0.0.1 only" in caplog.text
    finally:
        for sock in socks:
            sock.close()


def test_desktop_entry_quotes_and_marks_the_file() -> None:
    entry = window.desktop_entry("/home/a b/.local/bin/chassis")
    assert 'Exec="/home/a b/.local/bin/chassis" open --app\n' in entry
    assert "--root" not in entry
    assert "Icon=chassis" in entry and window.DESKTOP_MARKER in entry


def _ui(base: Path) -> Path:
    (base / "icons").mkdir(parents=True)
    for name in ("icon-512.png", "icon-192.png", "icon.svg"):
        (base / "icons" / name).write_bytes(b"x")
    return base


def test_desktop_install_and_uninstall(tmp_path: Path, xdg: Path) -> None:
    lines = window.desktop_install("/bin/true", _ui(tmp_path / "ui"))

    entry = xdg / "applications" / "chassis.desktop"
    assert entry.is_file() and len(lines) == 4
    assert (xdg / "icons" / "hicolor" / "512x512" / "apps" / "chassis.png").is_file()
    assert (xdg / "icons" / "hicolor" / "scalable" / "apps" / "chassis.svg").is_file()

    window.desktop_uninstall()
    assert not entry.exists()
    assert not list((xdg / "icons").rglob("chassis.*"))
    assert window.desktop_uninstall() == ["no chassis launcher installed"]


def test_uninstall_leaves_a_launcher_it_did_not_write(xdg: Path) -> None:
    entry = xdg / "applications" / "chassis.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\nName=mine\n", encoding="utf-8", newline="\n")
    assert "left alone" in window.desktop_uninstall()[0]
    assert entry.exists()


def test_install_without_ui_still_writes_the_launcher(tmp_path: Path, xdg: Path) -> None:
    lines = window.desktop_install("/bin/true", tmp_path / "missing")
    assert (xdg / "applications" / "chassis.desktop").is_file()
    assert "no icon" in lines[-1]


def test_the_server_file_records_when_the_server_started(tmp_path: Path) -> None:
    import json

    state = tmp_path / ".chassis"
    window.write_server_file(state, 8765, started_at=1000.0)
    payload = json.loads((state / window.SERVER_FILE).read_text(encoding="utf-8"))
    assert payload["started_at"] == 1000.0 and payload["port"] == 8765
    window.write_server_file(state, 8765)  # default: right now
    assert (
        json.loads((state / window.SERVER_FILE).read_text(encoding="utf-8"))["started_at"] > 1000.0
    )


def test_open_app_prefers_the_chassis_window_when_pywebview_is_there() -> None:
    calls: list[list[str]] = []
    started: list[tuple[str, bool]] = []
    used = window.open_url(
        "http://127.0.0.1:1/?x=1", True, login=True, which=_which("chromium", "xdg-open"),
        spawn=_opener(calls), window_available=lambda: True,
        start_window=lambda url, login: started.append((url, login)),
    )  # fmt: skip
    assert used == "window" and calls == []
    assert started == [("http://127.0.0.1:1/?x=1", True)]


def test_an_app_that_does_not_come_up_is_a_failure_with_no_browser_fallback() -> None:
    calls: list[list[str]] = []
    with pytest.raises(window.OpenFailed) as failed:
        window.open_url(
            "http://x/?code=c", True, which=_which("xdg-open"), spawn=_opener(calls),
            platform="linux", window_available=lambda: True,
            start_window=lambda url, login: ("failed", "exited: boom (log: /l/window.log)"),
        )  # fmt: skip
    assert calls == [] and failed.value.app and failed.value.url == "http://x/?code=c"
    assert "boom (log: /l/window.log)" in str(failed.value)


def test_a_slow_app_is_left_running_and_is_not_a_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    used = window.open_url(
        "http://x/", True, window_available=lambda: True,
        start_window=lambda url, login: ("slow", "the app has not reported within 20 s"),
    )  # fmt: skip
    assert used == "window" and "has not reported" in capsys.readouterr().out


def test_no_browser_is_a_failure_that_carries_the_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", lambda url: pytest.fail("webbrowser trusted"))
    calls: list[list[str]] = []
    with pytest.raises(window.OpenFailed) as failed:  # no xdg-open on Linux
        window.open_url("http://x/?code=c", False, which=_which(), platform="linux")
    assert not failed.value.app and failed.value.url == "http://x/?code=c"
    with pytest.raises(window.OpenFailed):  # xdg-open exits with an error
        window.open_url(
            "http://x/", False, which=_which("xdg-open"), spawn=_opener(calls, ok=False),
            platform="linux",
        )  # fmt: skip
    assert calls == [["/usr/bin/xdg-open", "http://x/"]]


def test_open_without_app_never_uses_the_window() -> None:
    calls: list[list[str]] = []
    window.open_url("http://x/", False, which=_which("xdg-open"), spawn=_opener(calls),
                    platform="linux", window_available=lambda: True)  # fmt: skip
    assert calls == [["/usr/bin/xdg-open", "http://x/"]]


def test_a_folder_opens_with_the_same_system_opener(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    window.open_target(tmp_path, which=_which("xdg-open"), spawn=_opener(calls), platform="linux")
    assert calls == [["/usr/bin/xdg-open", str(tmp_path)]]

    with pytest.raises(window.OpenFailed):
        window.open_target(tmp_path, which=_which(), spawn=_opener(calls), platform="linux")


def test_the_editor_is_the_set_command_or_the_first_one_found_on_path() -> None:
    assert userdirs.editor_path("code", _which("code", "zed")) == "/usr/bin/code"
    assert userdirs.editor_path("", _which("zed", "subl")) == "/usr/bin/zed"
    assert userdirs.editor_path("nope", _which("code", "zed")) is None
    assert userdirs.editor_path("", _which()) is None
    # The candidates are looked for in their own order: code, codium, cursor, zed, subl.
    assert userdirs.editor_path("", _which("subl", "cursor")) == "/usr/bin/cursor"


def test_open_in_editor_runs_an_argument_list_never_a_shell(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    used = window.open_in_editor(tmp_path, "", which=_which("code"), spawn=_opener(calls))
    assert used == "/usr/bin/code"
    assert calls == [["/usr/bin/code", str(tmp_path)]]

    with pytest.raises(window.EditorNotFound):
        window.open_in_editor(tmp_path, "nope", which=_which("code"), spawn=_opener(calls))
    with pytest.raises(window.OpenFailed):
        window.open_in_editor(
            tmp_path, "code", which=_which("code"), spawn=_opener(calls, ok=False)
        )  # fmt: skip


def test_the_editors_installed_here_are_detected_once_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PATH, JetBrains Toolbox scripts and flatpak exports; no terminal editor."""
    home = tmp_path / "home"
    scripts = home / ".local/share/JetBrains/Toolbox/scripts"
    scripts.mkdir(parents=True)
    for name in ("idea", "rustrover"):
        script = scripts / name
        script.write_text("#!/bin/sh\n")
        script.chmod(0o755)
    flatpak = tmp_path / "flatpak/bin"
    flatpak.mkdir(parents=True)
    (flatpak / "org.gnome.gedit").write_text("#!/bin/sh\n")
    monkeypatch.setattr(userdirs, "FLATPAK_EXPORTS", (str(flatpak),))

    found = userdirs.detect_editors(which=_which("code", "vim"), home=home)

    assert [(row["label"], Path(row["command"]).name) for row in found] == [
        ("VS Code", "code"),
        ("IntelliJ IDEA", "idea"),
        ("RustRover", "rustrover"),
        ("gedit", "org.gnome.gedit"),
    ]


def test_an_editor_icon_comes_from_its_desktop_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The icon of the .desktop entry, as a data URL; a generic one when missing."""
    home = tmp_path / "home"
    # Only the fake home: the test machine's own icons must not answer.
    monkeypatch.setattr(userdirs, "ICON_DIRS", ("~/.local/share/icons/hicolor",))
    monkeypatch.setattr(userdirs, "ICON_PIXMAPS", ("~/.local/share/pixmaps",))
    apps = home / ".local/share/applications"
    apps.mkdir(parents=True)
    (apps / "code.desktop").write_text(
        "[Desktop Entry]\nExec=/usr/bin/code %F\nIcon=code\n", encoding="utf-8"
    )
    icons = home / ".local/share/icons/hicolor/scalable/apps"
    icons.mkdir(parents=True)
    (icons / "code.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")

    found = userdirs.desktop_icon("/usr/bin/code", home)

    assert found is not None and found.startswith("data:image/svg+xml;base64,")
    assert userdirs.desktop_icon("/usr/bin/other", home) is None


def test_a_sublime_icon_is_found_under_the_editors_other_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``subl`` is a script; the icon lives in ``sublime_text.desktop``."""
    home = tmp_path / "home"
    monkeypatch.setattr(userdirs, "ICON_DIRS", ("~/.local/share/icons/hicolor",))
    monkeypatch.setattr(userdirs, "ICON_PIXMAPS", ("~/.local/share/pixmaps",))
    apps = home / ".local/share/applications"
    apps.mkdir(parents=True)
    (apps / "sublime_text.desktop").write_text(
        "[Desktop Entry]\nExec=/opt/sublime_text/sublime_text %F\nIcon=sublime-text\n",
        encoding="utf-8",
    )
    icons = home / ".local/share/icons/hicolor/48x48/apps"
    icons.mkdir(parents=True)
    (icons / "sublime-text.png").write_text("png", encoding="utf-8")

    found = userdirs.detect_editors(which=_which("subl"), home=home)

    assert [row["label"] for row in found] == ["Sublime Text"]
    assert found[0]["icon"].startswith("data:image/png;base64,")


def test_no_editor_installed_lists_nothing(tmp_path: Path) -> None:
    assert userdirs.detect_editors(which=lambda name: None, home=tmp_path) == []
