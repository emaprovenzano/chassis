"""No chassis process gets the login code in its arguments.

The audit harness read ``/proc/<pid>/cmdline`` while ``chassis open`` started the app window and
found the one-time code there. This test stands in for that harness: every argv of the app path
is captured and checked; the browser path is the one that documents its code in the address.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from chassis import appwindow, window


def test_the_app_path_builds_no_argv_with_a_code(
    tmp_path: Path,
) -> None:
    spawned: list[list[str]] = []

    def popen(argv: list[str], **_kwargs: object) -> SimpleNamespace:
        spawned.append(argv)
        storage = appwindow.storage_dir(tmp_path)
        storage.mkdir(parents=True, exist_ok=True)
        (storage / appwindow.READY_FILE).write_text("ok\n", encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    result = appwindow.start("http://chassis.localhost:8765/", tmp_path, login=True, popen=popen)

    assert result is None and spawned
    assert all("code=" not in arg for argv in spawned for arg in argv)

    started: list[tuple[str, bool]] = []
    used = window.open_url(
        "http://chassis.localhost:8765/p/a",
        True,
        login=True,
        window_available=lambda: True,
        start_window=lambda url, login: started.append((url, login)),
    )

    assert used == "window"
    assert started == [("http://chassis.localhost:8765/p/a", True)]
    assert all("code=" not in url for url, _ in started)


def test_the_window_command_never_contains_a_code() -> None:
    assert all(
        "code=" not in arg
        for arg in appwindow.window_command("http://chassis.localhost:8765/", login=True)
    )


@pytest.mark.parametrize("private", [False, True])
def test_no_window_argv_carries_a_code(private: bool) -> None:
    argv = appwindow.window_command(
        "http://chassis.localhost:8765/p/a", private=private, login=True
    )
    assert "--login" in argv
    assert all("code=" not in arg for arg in argv)
