"""``tests/fake_cli.py``: a sh script on POSIX, a .cmd file on Windows."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from fake_cli import fake_cli


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_fake_cli_is_a_sh_script_on_posix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    path = fake_cli(tmp_path, "fake", "hi 1.2.3")

    assert path == tmp_path / "fake"
    assert path.read_text(encoding="utf-8") == "#!/bin/sh\necho 'hi 1.2.3'\n"
    assert path.stat().st_mode & 0o111
    empty = fake_cli(tmp_path, "empty")
    assert empty.read_text(encoding="utf-8") == "#!/bin/sh\n"


def test_fake_cli_is_a_cmd_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    path = fake_cli(tmp_path, "fake", "hi 1.2.3")

    assert path == tmp_path / "fake.cmd"
    assert path.read_bytes() == b"@echo off\r\necho hi 1.2.3\r\n"
    empty = fake_cli(tmp_path, "empty")
    assert empty.read_bytes() == b"@echo off\r\n"
