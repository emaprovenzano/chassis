"""Whether the agents' own CLIs have an update, and the update run."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from chassis.engines.harnesses import Harness, HarnessTable
from chassis.engines.updates import (
    HarnessUpdateError,
    HarnessUpdates,
    installed_version,
    is_newer,
    npm_package_for,
    update_command,
)
from fake_cli import fake_cli


def cli_script(tmp_path: Path, body: str, name: str = "fake-cli") -> Path:
    match = re.fullmatch(r"echo '([^']*)'", body)
    if match is not None:
        return fake_cli(tmp_path, name, match.group(1))
    path = tmp_path / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


def fake_harness(tmp_path: Path, native: tuple[str, ...] = ()) -> Harness:
    return Harness(
        id="fake",
        label="Fake CLI",
        cli=str(cli_script(tmp_path, "echo 'fake 1.2.3'")),
        version_args=("--version",),
        npm_package="fake-pkg",
        update_native=native,
    )


def service(
    tmp_path: Path,
    harnesses: list[Harness],
    *,
    latest: str | None = "1.3.0",
    on_updated: Any = None,
) -> HarnessUpdates:
    def fetch(_package: str) -> str | None:
        if isinstance(latest, Exception):
            raise latest
        return latest

    return HarnessUpdates(
        HarnessTable(harnesses),
        state_dir=tmp_path,
        on_updated=on_updated,
        fetch_latest=fetch,
    )


def wait_status(updates: HarnessUpdates, status: str, timeout: float = 10.0) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = updates.results()
        if rows and rows[0].status == status:
            return rows[0]
        time.sleep(0.02)
    raise AssertionError(f"the update never reached {status}: {updates.results()}")


def test_the_version_is_the_first_x_y_z_the_cli_prints(tmp_path: Path) -> None:
    cli = cli_script(tmp_path, "echo 'fake-cli/2.4.1 (build 77)'")
    row = Harness(id="fake", label="Fake", cli=str(cli), version_args=("--version",))

    assert installed_version(row) == "2.4.1"
    broken = cli_script(tmp_path, "echo 'no version here'", name="broken")
    assert installed_version(Harness(id="b", label="B", cli=str(broken))) is None


def test_a_newer_latest_is_an_update_and_an_older_one_is_not() -> None:
    assert is_newer("2.4.1", "2.3.9") is True
    assert is_newer("2.4.1", "2.4.1") is False
    assert is_newer("2.3.9", "2.4.1") is False
    assert is_newer(None, "2.4.1") is False


def test_the_install_method_comes_from_the_real_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modules = tmp_path / "lib" / "node_modules"
    package = modules / "@anthropic-ai" / "claude-code"
    package.mkdir(parents=True)
    npm_cli = package / "cli.js"
    npm_cli.write_text("", encoding="utf-8")
    monkeypatch.setattr("chassis.engines.updates.shutil.which", lambda _: str(npm_cli))
    row = Harness(id="c", label="C", cli="claude", npm_package="@anthropic-ai/claude-code")
    assert update_command(row, None) == (
        "npm",
        ["npm", "install", "-g", "@anthropic-ai/claude-code@latest"],
    )

    monkeypatch.setattr(
        "chassis.engines.updates.shutil.which",
        lambda _: "/opt/homebrew/Cellar/x/1.0/bin/x",
    )
    brew = Harness(id="b", label="B", cli="x", update_native=("x", "update"))
    assert update_command(brew, None) == ("brew", ["brew", "upgrade", "x"])

    native = cli_script(tmp_path, "exit 0")
    monkeypatch.setattr("chassis.engines.updates.shutil.which", lambda _: str(native))
    row = Harness(id="n", label="N", cli="fake", update_native=("fake", "update"))
    assert update_command(row, None) == ("native", ["fake", "update"])
    assert update_command(Harness(id="u", label="U", cli="fake"), None) == ("unknown", [])


def test_the_npm_package_follows_the_installed_major(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OpenCode 2.x is published as @opencode/cli, 1.x as opencode-ai."""
    modules = tmp_path / "lib" / "node_modules"
    package = modules / "@opencode" / "cli"
    package.mkdir(parents=True)
    cli = package / "cli.js"
    cli.write_text("", encoding="utf-8")
    monkeypatch.setattr("chassis.engines.updates.shutil.which", lambda _: str(cli))
    row = Harness(
        id="opencode",
        label="OpenCode",
        cli="opencode",
        npm_package="opencode-ai",
        npm_packages={"2": "@opencode/cli"},
    )

    assert npm_package_for(row, "2.4.4") == "@opencode/cli"
    assert npm_package_for(row, "1.19.0") == "opencode-ai"
    assert npm_package_for(row, "unknown") == "opencode-ai"
    assert update_command(row, "2.4.4") == (
        "npm",
        ["npm", "install", "-g", "@opencode/cli@latest"],
    )


def test_a_check_asks_the_package_for_the_installed_major(tmp_path: Path) -> None:
    cli = cli_script(tmp_path, "echo 'opencode 2.4.4'")
    asked: list[str] = []
    row = Harness(
        id="opencode",
        label="OpenCode",
        cli=str(cli),
        version_args=("--version",),
        npm_package="opencode-ai",
        npm_packages={"2": "@opencode/cli"},
    )
    updates = HarnessUpdates(
        HarnessTable([row]),
        state_dir=tmp_path,
        fetch_latest=lambda package: asked.append(package) or "2.4.5",
    )

    assert updates.check(row) is not None
    assert asked == ["@opencode/cli"]


def npm_harness(tmp_path: Path, *, writable: bool) -> Harness:
    """A fake npm-installed CLI under a node_modules chassis may or may not write."""
    modules = tmp_path / "lib" / "node_modules"
    package = modules / "pkg"
    package.mkdir(parents=True)
    cli = package / "cli.js"
    cli.write_text("#!/bin/sh\necho 'pkg 1.2.3'\n", encoding="utf-8", newline="\n")
    cli.chmod(0o755)
    if not writable:
        modules.chmod(0o555)
    return Harness(id="pkg", label="Pkg", cli=str(cli), npm_package="pkg")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_an_npm_install_chassis_cannot_write_is_admin_only(
    tmp_path: Path,
) -> None:
    row = npm_harness(tmp_path, writable=False)
    try:
        assert update_command(row, None) == (
            "npm_admin",
            ["sudo", "npm", "install", "-g", "pkg@latest"],
        )
    finally:
        (tmp_path / "lib" / "node_modules").chmod(0o755)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_an_admin_install_is_never_run_by_chassis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = npm_harness(tmp_path, writable=False)
    try:
        assert update_command(row, None)[0] == "npm_admin"
        updates = service(tmp_path, [row])
        assert updates.check(row) is not None

        with pytest.raises(HarnessUpdateError) as refused:
            updates.start_update("pkg")

        assert refused.value.code == "update_unknown_method"
        assert refused.value.params == {"agent": "Pkg"}
    finally:
        (tmp_path / "lib" / "node_modules").chmod(0o755)


def test_a_check_records_the_versions_and_the_update(tmp_path: Path) -> None:
    updates = service(tmp_path, [fake_harness(tmp_path)])

    row = updates.check(fake_harness(tmp_path))

    assert row is not None
    assert (row.installed, row.latest, row.available) == ("1.2.3", "1.3.0", True)
    assert updates.results()[0].harness == "fake"


def test_a_failed_check_keeps_the_last_answer(tmp_path: Path) -> None:
    updates = service(tmp_path, [fake_harness(tmp_path)])
    assert updates.check(fake_harness(tmp_path)) is not None

    def offline(_package: str) -> str | None:
        raise OSError("offline")

    updates._fetch_latest = offline  # noqa: SLF001 - the test turns the network off
    assert updates.check(fake_harness(tmp_path)) is None
    assert updates.results()[0].latest == "1.3.0"


def test_the_version_moves_when_a_check_or_an_update_run_changes(tmp_path: Path) -> None:
    """The UI follows this number to hear the first check that starts with the server."""
    command = (sys.executable, "-c", "pass")
    harness = fake_harness(tmp_path, native=command)
    updates = service(tmp_path, [harness])
    assert updates.version == 0

    updates.check(harness)
    assert updates.version == 1  # the first answer counts: the UI loaded [] before it
    updates.check(harness)
    assert updates.version == 1  # the same answer moves nothing

    updates._fetch_latest = lambda _package: "2.0.0"  # noqa: SLF001 - a new published version
    updates.check(harness)
    assert updates.version == 2

    updates.start_update("fake")
    assert updates.version == 3  # running
    wait_status(updates, "done")
    assert updates.version >= 4  # done, and the new version the check answered


def test_the_update_runs_its_argv_and_refreshes_on_success(tmp_path: Path) -> None:
    stamp = tmp_path / "updated.txt"
    command = (sys.executable, "-c", f"open({str(stamp)!r}, 'w').write('up')")
    harness = fake_harness(tmp_path, native=command)
    updated: list[str] = []
    updates = service(tmp_path, [harness], on_updated=updated.append)
    updates.check(harness)

    running = updates.start_update("fake")
    assert running.status == "running"

    row = wait_status(updates, "done")
    assert row.exit_code == 0
    assert stamp.read_text(encoding="utf-8") == "up"
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and updated != ["fake"]:
        time.sleep(0.02)
    assert updated == ["fake"]
    assert Path(row.log_path or "").is_file()


@pytest.mark.skipif(sys.platform == "win32", reason="the fake updater is a sh script")
def test_a_second_update_of_the_same_cli_is_refused(tmp_path: Path) -> None:
    sleeper = cli_script(tmp_path, "sleep 1", name="slow-updater")
    harness = fake_harness(tmp_path, native=(str(sleeper),))
    updates = service(tmp_path, [harness])
    updates.check(harness)

    updates.start_update("fake")
    with pytest.raises(HarnessUpdateError) as refused:
        updates.start_update("fake")

    assert refused.value.code == "update_running"
    assert refused.value.params == {"agent": "Fake CLI"}
    wait_status(updates, "done")


def test_an_unknown_method_starts_nothing(tmp_path: Path) -> None:
    harness = fake_harness(tmp_path)
    updates = service(tmp_path, [harness])
    updates.check(harness)

    with pytest.raises(HarnessUpdateError) as refused:
        updates.start_update("fake")

    assert refused.value.code == "update_unknown_method"
    assert refused.value.params == {"agent": "Fake CLI"}
