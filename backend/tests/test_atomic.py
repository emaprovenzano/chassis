"""Replacing a file a reader has open: Windows refuses, so it is retried there."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from chassis.core import atomic


def fail_times(times: int, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = os.replace

    def flaky(src: Path, dst: Path) -> None:
        calls.append(1)
        if len(calls) <= times:
            raise PermissionError(13, "sharing violation")
        real(src, dst)

    monkeypatch.setattr(atomic.os, "replace", flaky)
    monkeypatch.setattr(atomic.time, "sleep", lambda _s: None)
    return calls


def files(tmp_path: Path) -> tuple[Path, Path]:
    src, dst = tmp_path / "a.tmp", tmp_path / "a"
    src.write_text("new", encoding="utf-8")
    dst.write_text("old", encoding="utf-8")
    return src, dst


def test_on_windows_a_sharing_violation_is_retried(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(atomic, "WINDOWS", True)
    calls = fail_times(3, monkeypatch)
    src, dst = files(tmp_path)

    atomic.replace(src, dst)

    assert dst.read_text(encoding="utf-8") == "new" and len(calls) == 4


def test_on_windows_it_gives_up_after_the_attempts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(atomic, "WINDOWS", True)
    calls = fail_times(10_000, monkeypatch)
    src, dst = files(tmp_path)

    with pytest.raises(PermissionError):
        atomic.replace(src, dst)

    assert len(calls) == atomic.ATTEMPTS and dst.read_text(encoding="utf-8") == "old"


def test_elsewhere_a_permission_error_is_a_real_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(atomic, "WINDOWS", False)
    calls = fail_times(1, monkeypatch)
    src, dst = files(tmp_path)

    with pytest.raises(PermissionError):
        atomic.replace(src, dst)

    assert len(calls) == 1
