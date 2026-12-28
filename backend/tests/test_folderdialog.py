"""Folder dialog command building, with fake tools and a fake runner."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from chassis.projects import folderdialog as fd


def have(*names: str):  # noqa: ANN201
    return lambda name: f"/usr/bin/{name}" if name in names else None


def done(out: str, code: int = 0):  # noqa: ANN201
    return lambda *a, **k: subprocess.CompletedProcess(a, code, out, "")


def test_linux_prefers_zenity_then_kdialog(tmp_path: Path) -> None:
    zen = fd.build_command("linux", have("zenity", "kdialog"), tmp_path)
    assert zen[:3] == ["zenity", "--file-selection", "--directory"]
    assert f"--filename={tmp_path}/" in zen
    kde = fd.build_command("linux", have("kdialog"), tmp_path)
    assert kde[0] == "kdialog" and kde[-1] == str(tmp_path)


def test_macos_and_windows_commands() -> None:
    assert fd.build_command("darwin", have("osascript"))[0] == "osascript"
    win = fd.build_command("win32", have("powershell"))
    assert win[0].endswith("powershell") and "FolderBrowserDialog" in win[-1]
    assert fd.build_command("win32", have("pwsh"))[0].endswith("pwsh")


def test_none_when_no_tool_exists() -> None:
    assert fd.build_command("linux", have()) is None
    assert fd.build_command("darwin", have()) is None
    with pytest.raises(fd.NoDialog):
        fd.choose_folder(platform="linux", which=have())


def test_choose_returns_the_path_or_none_on_cancel() -> None:
    kw = {"platform": "linux", "which": have("zenity")}
    assert fd.choose_folder(run=done("/home/a/proj\n"), **kw) == str(Path("/home/a/proj"))
    assert fd.choose_folder(run=done("", 1), **kw) is None
    assert fd.choose_folder(run=done("/x", 1), **kw) is None


def test_a_failing_tool_means_no_dialog() -> None:
    def boom(*a, **k):  # noqa: ANN002, ANN003, ANN202
        raise OSError("no display")

    with pytest.raises(fd.NoDialog):
        fd.choose_folder(platform="linux", which=have("zenity"), run=boom)


def test_file_mode_asks_for_a_bundle_file_in_every_tool(tmp_path: Path) -> None:
    zen = fd.build_command("linux", have("zenity"), tmp_path, file=True)
    assert "--directory" not in zen and "--file-filter=Memory backup | *.bundle" in zen
    kde = fd.build_command("linux", have("kdialog"), tmp_path, file=True)
    assert "--getopenfilename" in kde and kde[-1].startswith("*.bundle|")
    mac = fd.build_command("darwin", have("osascript"), file=True)
    assert "choose file" in mac[-1] and '"bundle"' in mac[-1]
    win = fd.build_command("win32", have("powershell"), file=True)
    assert "OpenFileDialog" in win[-1] and "*.bundle" in win[-1]


def test_choose_a_file_returns_its_path() -> None:
    kw = {"platform": "linux", "which": have("zenity"), "file": True}
    assert fd.choose_folder(run=done("/home/a/m.bundle\n"), **kw) == str(Path("/home/a/m.bundle"))
