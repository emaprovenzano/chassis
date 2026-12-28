"""The app's system libraries: ldd output, package names per distro, the message."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from chassis import appcheck, cli
from chassis.engines.harnesses import HarnessTable

FEDORA = 'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=44\n'
UBUNTU = 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n'
ARCH_LIKE = 'NAME="EndeavourOS"\nID=endeavouros\nID_LIKE=arch\n'
MINT = 'ID=linuxmint\nID_LIKE="ubuntu debian"\n'


@pytest.mark.parametrize(
    ("text", "family"),
    [(FEDORA, "dnf"), (UBUNTU, "apt"), (ARCH_LIKE, "pacman"), (MINT, "apt"), ("ID=nixos\n", None)],
)
def test_the_distro_family_comes_from_id_and_id_like(text: str, family: str | None) -> None:
    assert appcheck.distro_family(text) == family


def test_every_library_has_a_package_for_each_family() -> None:
    assert all(
        len(names) == len(appcheck.FAMILIES) and all(names) for names in appcheck.PACKAGES.values()
    )


@pytest.mark.parametrize(
    ("family", "expected"),
    [
        ("dnf", "sudo dnf install -y libglvnd-egl libxkbcommon"),
        ("apt", "sudo apt install -y libegl1 libxkbcommon0"),
        ("pacman", "sudo pacman -S --needed libglvnd libxkbcommon"),
    ],
)
def test_the_install_command_names_each_package_once(family: str, expected: str) -> None:
    assert appcheck.install_command(["libxkbcommon.so.0", "libEGL.so.1"], family) == expected
    nss = appcheck.install_command(["libnss3.so", "libsmime3.so", "libnssutil3.so"], "apt")
    assert nss == "sudo apt install -y libnss3"
    assert appcheck.install_command(["libxkbcommon.so.0"], None) is None
    assert appcheck.install_command(["libunknown.so.1"], family) is None


def test_the_report_is_a_short_head_wrapped_libraries_and_the_command_alone() -> None:
    kind, label, text = appcheck.report(["libxkbcommon.so.0", "libEGL.so.1"], FEDORA)
    assert (kind, label) == ("error", "app")
    lines = text.split("\n")
    assert lines[0] == "the chassis app needs 2 system libraries that are missing:"
    assert lines[1].strip() == "libxkbcommon.so.0, libEGL.so.1" and lines[1].startswith(" " * 13)
    assert lines[2].strip() == "install them with:"
    # the command is alone on its line, no prefix, no indent: it can be copied whole
    assert "sudo dnf install -y libglvnd-egl libxkbcommon" in lines
    assert "chassis --browser" in lines[-1] and lines[-1].startswith(" " * 13)


def test_a_long_library_list_wraps_in_lines_that_fit_a_terminal() -> None:
    names = sorted(set(appcheck.PACKAGES) - set(appcheck.PROGRAMS))
    text = appcheck.report(names, FEDORA)[2]
    assert f"needs {len(names)} system libraries" in text
    assert max(len(line) for line in text.split("\n") if "sudo" not in line) < 100
    assert text.count("\n") > 5


def test_an_unknown_distro_gets_the_list_and_its_package_manager() -> None:
    text = appcheck.report(["libxkbcommon.so.0"], "ID=nixos\n")[2]
    assert "libxkbcommon.so.0" in text and "with your package manager" in text
    assert "needs 1 system library that is missing" in text


def test_missing_libraries_are_every_not_found_line_of_ldd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outputs = {
        "a.so": "\tlibxkbcommon.so.0 => not found\n\tlibc.so.6 => /lib64/libc.so.6 (0x1)\n",
        "b.so": "\tlibEGL.so.1 => not found\n\tlibxkbcommon.so.0 => not found\n",
    }

    def run(argv: list[str], **_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(stdout=outputs[Path(argv[1]).name])

    monkeypatch.setattr(appcheck.sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", run)
    files = [tmp_path / "a.so", tmp_path / "b.so"]
    assert appcheck.missing_libraries(files) == ["libEGL.so.1", "libxkbcommon.so.0"]


def test_nothing_is_checked_off_linux_or_without_ldd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(appcheck.sys, "platform", "darwin")
    assert appcheck.missing_libraries([tmp_path / "a.so"]) == []

    def no_ldd(*_a: object, **_k: object) -> None:
        raise FileNotFoundError("ldd")

    monkeypatch.setattr(appcheck.sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", no_ldd)
    assert appcheck.missing_libraries([tmp_path / "a.so"]) == []


def test_doctor_reports_and_exits_by_the_result(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("chassis.engines.harnesses.load_harnesses", lambda: HarnessTable([]))
    monkeypatch.setattr(cli.appwindow, "available", lambda: False)
    assert cli.main(["doctor"]) == 0 and "not installed" in capsys.readouterr().out
    monkeypatch.setattr(cli.appwindow, "available", lambda: True)
    monkeypatch.setattr(appcheck, "preflight", lambda: None)
    assert (
        cli.main(["doctor"]) == 0
        and "folder picker of the app are there" in capsys.readouterr().out
    )
    row = ("error", "app", "missing system libraries: libxkbcommon.so.0")
    monkeypatch.setattr(appcheck, "preflight", lambda: row)
    assert cli.main(["doctor"]) == 1 and "libxkbcommon.so.0" in capsys.readouterr().err


def test_doctor_prints_one_block_when_the_output_is_not_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A piped run prints exactly the rows it always did, with no progress line."""
    from chassis.connections import login as login_module
    from chassis.engines.harnesses import Harness

    harnesses = [Harness(id="claude-code", label="Claude Code", command="claude", verified=True)]
    monkeypatch.setattr("chassis.engines.harnesses.load_harnesses", lambda: HarnessTable(harnesses))
    monkeypatch.setattr(cli.appwindow, "available", lambda: False)
    monkeypatch.setattr(cli, "_git_identity_row", lambda: ("ok", "git", "git commits as Ada"))
    monkeypatch.setattr(cli.inotify, "row", lambda: None)
    monkeypatch.setattr(login_module, "login_of", lambda harness: login_module.Login("ok"))

    assert cli.main(["doctor"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""  # no progress line off a terminal
    assert captured.out.splitlines() == [
        "ok      app    not installed: chassis opens in your browser",
        "ok      git    git commits as Ada",
        "ok      login  Claude Code: credentials present (no expiry known)",
    ]


def test_doctor_shows_what_it_is_checking_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On a terminal one progress line per check, and each row printed as soon as it is
    ready."""
    from chassis.commands import output
    from chassis.connections import login as login_module
    from chassis.engines.harnesses import Harness

    harnesses = [
        Harness(id="claude-code", label="Claude Code", command="claude", verified=True),
        Harness(id="opencode", label="OpenCode", command="opencode", verified=True),
    ]
    monkeypatch.setattr("chassis.engines.harnesses.load_harnesses", lambda: HarnessTable(harnesses))
    monkeypatch.setattr(cli.appwindow, "available", lambda: True)
    monkeypatch.setattr(appcheck, "preflight", lambda: None)
    monkeypatch.setattr(cli, "_git_identity_row", lambda: ("ok", "git", "git commits as Ada"))
    monkeypatch.setattr(cli.inotify, "row", lambda: None)
    monkeypatch.setattr(login_module, "login_of", lambda harness: login_module.Login("ok"))
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(output, "is_tty", lambda stream=None: True)
    steps: list[str] = []
    monkeypatch.setattr(output.Progress, "step", lambda self, text: steps.append(text))

    assert cli.main(["doctor"]) == 0
    assert len(steps) == 4  # the app, git, then one per agent
    assert "checking git" in steps[1]
    assert "checking Claude Code" in steps[2] and "checking OpenCode" in steps[3]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok      app    the system libraries and the folder picker")
    assert lines[1] == "ok      git    git commits as Ada"
    assert lines[2] == "ok      login  Claude Code: credentials present (no expiry known)"
    assert lines[3] == "ok      login  OpenCode: credentials present (no expiry known)"


def test_doctor_reports_the_git_identity_or_says_it_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A commit with no identity stops an agent, so doctor says it up front."""

    def identity(name: str, email: str):
        def fake(argv, **_kwargs):
            value = {"user.name": name, "user.email": email}[argv[-1]]
            return subprocess.CompletedProcess(argv, 0 if value else 1, value, "")

        return fake

    monkeypatch.setattr(subprocess, "run", identity("Ada", "ada@example.com"))
    assert cli._git_identity_row() == ("ok", "git", "git commits as Ada")

    monkeypatch.setattr(subprocess, "run", identity("Ada", ""))
    assert cli._git_identity_row() == (
        "warn",
        "git",
        "no git identity: set git config --global user.name and user.email",
    )

    def missing(*_args, **_kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", missing)
    assert cli._git_identity_row() == ("warn", "git", "git is not installed")

    def timed_out(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("git", 5)

    monkeypatch.setattr(subprocess, "run", timed_out)
    assert cli._git_identity_row() == ("warn", "git", "git did not answer")


def test_the_folder_picker_is_one_command_with_the_libraries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(appcheck.sys, "platform", "linux")
    assert appcheck.missing_programs(lambda name: None) == ["zenity"]
    assert (
        appcheck.missing_programs(lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
        == []
    )
    monkeypatch.setattr(appcheck.sys, "platform", "darwin")
    assert appcheck.missing_programs(lambda name: None) == []
    for family, line in [
        ("dnf", "sudo dnf install -y libxkbcommon zenity"),
        ("apt", "sudo apt install -y libxkbcommon0 zenity"),
        ("pacman", "sudo pacman -S --needed libxkbcommon zenity"),
    ]:
        assert appcheck.install_command(["libxkbcommon.so.0", "zenity"], family) == line
    text = appcheck.report(["libxkbcommon.so.0", "zenity"], FEDORA)[2]
    assert "needs 1 system library that is missing" in text
    assert "the folder picker needs a program to choose folders, zenity or kdialog:" in text
    only = appcheck.report(["zenity"], FEDORA)[2]
    assert "the chassis app needs a program to choose folders, zenity or kdialog:" in only
    assert "sudo dnf install -y zenity" in only.split("\n")
