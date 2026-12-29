"""Linux inotify instances: the limit, used fds and the doctor row."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from chassis.core import inotify


def write_limit(path: Path, value: str) -> None:
    path.write_text(value, encoding="utf-8")


def test_limit_is_read_from_the_limit_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inotify.sys, "platform", "linux")
    monkeypatch.setattr(inotify, "LIMIT_FILE", tmp_path / "max_user_instances")
    write_limit(inotify.LIMIT_FILE, "1024\n")

    assert inotify.limit() == 1024


def test_limit_is_none_off_linux_or_when_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inotify, "LIMIT_FILE", tmp_path / "missing")
    assert inotify.limit() is None

    write_limit(inotify.LIMIT_FILE, "not a number\n")
    assert inotify.limit() is None

    write_limit(inotify.LIMIT_FILE, "128\n")
    monkeypatch.setattr(inotify.sys, "platform", "darwin")
    assert inotify.limit() is None


def pid_with_fds(proc: Path, pid: str, fds: dict[str, str]) -> None:
    fd_dir = proc / pid / "fd"
    fd_dir.mkdir(parents=True)
    for name, target in fds.items():
        os.symlink(target, fd_dir / name)


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc fd links, Linux only")
def test_used_counts_only_the_users_inotify_fds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc = tmp_path / "proc"
    pid_with_fds(
        proc,
        "100",
        {"0": "anon_inode:inotify", "1": "anon_inode:[eventfd]", "2": "anon_inode:inotify"},
    )
    pid_with_fds(proc, "200", {"3": "anon_inode:inotify", "4": "/tmp/file"})
    (proc / "self").mkdir()
    monkeypatch.setattr(inotify, "PROC", proc)

    assert inotify.used() == 3

    monkeypatch.setattr(inotify.os, "getuid", lambda: os.stat(proc).st_uid + 1)
    assert inotify.used() == 0


def test_row_says_how_many_instances_are_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inotify.sys, "platform", "linux")
    monkeypatch.setattr(inotify, "LIMIT_FILE", tmp_path / "max_user_instances")
    monkeypatch.setattr(inotify, "used", lambda: 3)
    write_limit(inotify.LIMIT_FILE, "128\n")

    assert inotify.row() == (
        "ok",
        "system",
        "enough file watchers for the agents (125 of 128 free)",
    )


def test_row_warns_when_few_instances_are_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inotify.sys, "platform", "linux")
    monkeypatch.setattr(inotify, "LIMIT_FILE", tmp_path / "max_user_instances")
    monkeypatch.setattr(inotify, "used", lambda: 10)
    write_limit(inotify.LIMIT_FILE, "16\n")

    assert inotify.row() == (
        "warn",
        "system",
        f"only 6 of 16 instances free: agents can hang at start. Raise the limit: {inotify.FIX}",
    )


def test_row_is_none_without_a_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inotify, "LIMIT_FILE", tmp_path / "missing")
    assert inotify.row() is None
