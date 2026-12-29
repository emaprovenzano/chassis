"""The desktop launchers of Linux, Windows and macOS, and the icons they write."""

from __future__ import annotations

import os
import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from chassis import cli, launchers
from chassis.commands import misc
from chassis.core import userdirs


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    return tmp_path


def _ui(base: Path) -> Path:
    (base / "icons").mkdir(parents=True)
    for name, data in (
        ("icon-192.png", b"\x89PNG\r\n\x1a\n192"),
        ("icon-512.png", b"\x89PNG\r\n\x1a\n512"),
        ("icon.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
    ):
        (base / "icons" / name).write_bytes(data)
    return base


def _linux_entry() -> Path:
    home = os.environ.get("XDG_DATA_HOME", "")
    base = Path(home) if home else Path.home() / ".local" / "share"
    return base / "applications" / "chassis.desktop"


def test_desktop_entry_runs_start_and_marks_the_file() -> None:
    entry = launchers.desktop_entry("/home/a b/.local/bin/chassis")
    assert 'Exec="/home/a b/.local/bin/chassis" start\n' in entry
    assert "open --app" not in entry
    assert "--root" not in entry
    assert "Icon=chassis" in entry and launchers.DESKTOP_MARKER in entry


def test_ico_holds_the_png_as_it_is() -> None:
    png = b"\x89PNG\r\n\x1a\npayload"
    data = launchers.ico_bytes(png)

    assert data[:6] == struct.pack("<HHH", 0, 1, 1)
    assert len(data[6:22]) == 16
    assert struct.unpack("<BBBBHHII", data[6:22]) == (192, 192, 0, 0, 1, 32, len(png), 22)
    assert data[22:] == png
    assert len(data) == 22 + len(png)


def test_icns_holds_the_png_in_one_block() -> None:
    png = b"\x89PNG\r\n\x1a\npayload"
    data = launchers.icns_bytes(png)

    assert data[:4] == b"icns"
    assert struct.unpack(">I", data[4:8])[0] == len(data) == 16 + len(png)
    assert data[8:12] == b"ic09"
    assert struct.unpack(">I", data[12:16])[0] == 8 + len(png)
    assert data[16:] == png


def test_the_mac_plist_has_the_fields_and_the_marker() -> None:
    data = plistlib.loads(launchers.plist_bytes("1.2.3"))

    assert data["CFBundleName"] == "chassis"
    assert data["CFBundleIdentifier"] == "ai.chassis.launcher"
    assert data["CFBundleShortVersionString"] == "1.2.3"
    assert data["CFBundleVersion"] == "1.2.3"
    assert data["CFBundleExecutable"] == "chassis"
    assert data["CFBundleIconFile"] == "chassis.icns"
    assert data["XChassis"] is True


def test_the_mac_script_goes_through_the_shell_without_dollar_zero() -> None:
    script = launchers.mac_script("/path with space/chassis")

    assert script.startswith("#!/bin/sh\n")
    assert "$0" not in script
    assert 'exec "${SHELL:-/bin/zsh}" -ilc ' in script


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell script")
def test_the_mac_script_runs_chassis_from_a_path_with_space_and_apostrophe(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "dir with space and it's"
    folder.mkdir()
    record = tmp_path / "recorded.txt"
    fake = folder / "chassis"
    fake.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "{record}"\n', encoding="utf-8", newline="\n"
    )
    fake.chmod(0o755)
    script = tmp_path / "chassis"
    script.write_text(launchers.mac_script(str(fake)), encoding="utf-8", newline="\n")
    script.chmod(0o755)

    subprocess.run(
        [str(script)], env={**os.environ, "SHELL": "/bin/bash"}, check=True, capture_output=True
    )

    assert record.read_text(encoding="utf-8").splitlines() == ["start"]


def test_windows_shortcut_values(tmp_path: Path) -> None:
    python = tmp_path / "python.exe"
    home = tmp_path / "home"
    icon = tmp_path / "chassis.ico"

    values = launchers.windows_shortcut_values(str(python), home, icon)

    assert values["target"] == str(tmp_path / "pythonw.exe")
    assert values["arguments"] == "-P -m chassis start"
    assert values["working_directory"] == str(home)
    assert values["description"] == "chassis launcher"
    assert values["icon"].split(",")[0] == str(icon)


def test_desktop_install_uses_which_when_given_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        launchers.shutil,
        "which",
        lambda name: seen.append(name) or "/opt/chassis/bin/chassis",
    )
    launchers.desktop_install(None, _ui(tmp_path / "ui"), platform="linux")

    assert seen == ["chassis"]
    exe = str(Path("/opt/chassis/bin/chassis").resolve())
    assert _linux_entry().read_text(encoding="utf-8") == launchers.desktop_entry(exe)


def test_linux_desktop_install_and_uninstall(tmp_path: Path) -> None:
    ui = _ui(tmp_path / "ui")
    lines = launchers.desktop_install("/bin/true", ui, platform="linux")

    entry = _linux_entry()
    assert entry.is_file() and len(lines) == 4
    text = entry.read_text(encoding="utf-8")
    assert " start\n" in text and "open --app" not in text
    assert (Path(os.environ["XDG_DATA_HOME"]) / "icons/hicolor/512x512/apps/chassis.png").is_file()
    assert (Path(os.environ["XDG_DATA_HOME"]) / "icons/hicolor/scalable/apps/chassis.svg").is_file()
    assert launchers.desktop_install("/bin/true", ui, platform="linux") == lines  # twice: same

    launchers.desktop_uninstall(platform="linux")
    assert not entry.exists()
    assert not list((Path(os.environ["XDG_DATA_HOME"]) / "icons").rglob("chassis.*"))
    assert launchers.desktop_uninstall(platform="linux") == ["no chassis launcher installed"]


def test_uninstall_leaves_a_launcher_it_did_not_write() -> None:
    entry = _linux_entry()
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\nName=mine\n", encoding="utf-8", newline="\n")

    assert "left alone" in launchers.desktop_uninstall(platform="linux")[0]
    assert entry.exists()


def test_install_without_ui_still_writes_the_launcher(tmp_path: Path) -> None:
    lines = launchers.desktop_install("/bin/true", tmp_path / "missing", platform="linux")

    assert _linux_entry().is_file()
    assert "no icon" in lines[-1]


def test_desktop_install_cli_works_when_chassis_is_not_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "bin" / "chassis"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setattr(sys, "argv", [str(fake), "desktop", "install"])
    monkeypatch.setenv("PATH", "")
    seen: list[str | None] = []
    monkeypatch.setattr(misc, "desktop_install", lambda exe: seen.append(exe) or [])

    assert cli.main(["desktop", "install"]) == 0
    assert seen == [str(fake.resolve())]


@pytest.mark.parametrize("plist", [b"not a plist", plistlib.dumps({"CFBundleName": "mine"})])
def test_mac_install_refuses_a_bundle_it_did_not_write(tmp_path: Path, plist: bytes) -> None:
    app = Path.home() / "Applications" / "chassis.app"
    contents = app / "Contents"
    contents.mkdir(parents=True)
    info = contents / "Info.plist"
    info.write_bytes(plist)
    sentinel = contents / "keep.txt"
    sentinel.write_text("mine", encoding="utf-8", newline="\n")
    before = {p.name: p.read_bytes() for p in contents.iterdir() if p.is_file()}

    with pytest.raises(RuntimeError, match="was not written by chassis: left alone"):
        launchers.desktop_install(
            str(tmp_path / "chassis"), _ui(tmp_path / "ui"), platform="darwin"
        )

    assert {p.name: p.read_bytes() for p in contents.iterdir() if p.is_file()} == before
    assert not (contents / "MacOS").exists()
    assert not (contents / "Resources").exists()


def test_mac_bundle_install_and_uninstall_with_marker(tmp_path: Path) -> None:
    ui = _ui(tmp_path / "ui")
    lines = launchers.desktop_install(str(tmp_path / "bin" / "chassis"), ui, platform="darwin")

    app = Path.home() / "Applications" / "chassis.app"
    plist = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert plist["XChassis"] is True and plist["CFBundleIdentifier"] == "ai.chassis.launcher"
    icns = (app / "Contents/Resources/chassis.icns").read_bytes()
    assert icns[:4] == b"icns" and struct.unpack(">I", icns[4:8])[0] == len(icns)
    script = app / "Contents/MacOS/chassis"
    assert script.read_text(encoding="utf-8").startswith("#!/bin/sh\n")
    if os.name == "posix":
        assert script.stat().st_mode & 0o777 == 0o755
    assert len(lines) == 2
    assert (
        launchers.desktop_install(str(tmp_path / "bin" / "chassis"), ui, platform="darwin") == lines
    )

    launchers.desktop_uninstall(platform="darwin")
    assert not app.exists()
    assert launchers.desktop_uninstall(platform="darwin") == ["no chassis launcher installed"]


def test_mac_uninstall_keeps_what_it_did_not_write_and_never_follows_a_link(
    tmp_path: Path,
) -> None:
    app = Path.home() / "Applications" / "chassis.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(
        plistlib.dumps({"CFBundleName": "mine", "XChassis": False})
    )
    assert "left alone" in launchers.desktop_uninstall(platform="darwin")[0]
    assert app.exists()

    shutil.rmtree(app)
    outside = tmp_path / "outside" / "chassis.app"
    (outside / "Contents").mkdir(parents=True)
    (outside / "Contents/Info.plist").write_bytes(launchers.plist_bytes())
    app.parent.mkdir(parents=True, exist_ok=True)
    app.symlink_to(outside, target_is_directory=True)

    assert "link" in launchers.desktop_uninstall(platform="darwin")[0].lower()
    assert outside.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="real Windows shortcut")
def test_windows_shortcut_install_read_and_uninstall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    python = tmp_path / "python.exe"
    python.write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    monkeypatch.setattr(launchers.sys, "executable", str(python))
    fake = tmp_path / "chassis.exe"
    fake.write_bytes(b"")

    launchers.desktop_install(str(fake), _ui(tmp_path / "ui"), platform="win32")

    lnk = (
        Path(os.environ["APPDATA"])
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "chassis.lnk"
    )
    assert lnk.is_file()
    assert (userdirs.data_dir() / "chassis.ico").read_bytes() == launchers.ico_bytes(
        (tmp_path / "ui/icons/icon-192.png").read_bytes()
    )
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CHASSIS_LNK); "
        "Write-Output ($s.TargetPath + '|' + $s.Arguments + '|' + $s.IconLocation + '|' "
        "+ $s.Description)"
    )
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "CHASSIS_LNK": str(lnk)},
        capture_output=True,
        text=True,
        check=True,
    )
    target, arguments, icon, description = done.stdout.strip().split("|")
    assert Path(target).name == "pythonw.exe"
    assert arguments == "-P -m chassis start"
    assert icon.split(",")[0] == str(userdirs.data_dir() / "chassis.ico")
    assert description == "chassis launcher"

    launchers.desktop_uninstall(platform="win32")
    assert not lnk.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="real macOS app bundle")
def test_macos_bundle_passes_plutil_and_its_script_runs_chassis(tmp_path: Path) -> None:
    record = tmp_path / "recorded.txt"
    fake = tmp_path / "chassis"
    fake.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "{record}"\n', encoding="utf-8", newline="\n"
    )
    fake.chmod(0o755)
    launchers.desktop_install(str(fake), _ui(tmp_path / "ui"), platform="darwin")
    app = Path.home() / "Applications" / "chassis.app"

    subprocess.run(
        ["plutil", "-lint", str(app / "Contents/Info.plist")],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [str(app / "Contents/MacOS/chassis")],
        env={**os.environ, "SHELL": "/bin/sh"},
        check=True,
        capture_output=True,
    )
    assert record.read_text(encoding="utf-8").splitlines() == ["start"]
