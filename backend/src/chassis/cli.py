"""Command line entry point: ``chassis`` (serve the current project) and its subcommands."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable, Sequence

from . import appcheck, appwindow
from .commands import (
    common,
    context,
    launcher,
    memcli,
    memory,
    misc,
    output,
    project,
    purge,
    server,
    sessions,
    spec,
    worktrees,
)
from .commands.common import EXIT_ERROR, EXIT_NOT_RUNNING, EXIT_OK, EXIT_USAGE
from .commands.parser import (
    COMMANDS,
    DEFAULT_PORT,
    LOG_LEVELS,
    MEM_COMMANDS,
    TODO_COMMANDS,
    build_parser,
    canonical,
)
from .core import inotify
from .core.discovery import DiscoveryError, discover_root
from .core.procs import resolve_executable

Handler = Callable[[argparse.Namespace], int]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        args = ["start"]
    elif args[0] not in COMMANDS and args[0] not in ("-h", "--help"):
        if args[0].startswith("-"):
            args.insert(0, "start")  # `chassis --root X`: the default command with options
        else:
            build_parser().error(f"unknown command {args[0]!r} (try: chassis --help)")
    return canonical(build_parser().parse_args(args))


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return _run(args)
    except DiscoveryError as exc:
        output.emit([("error", "project", str(exc))])
        return EXIT_USAGE


def _token(_args: argparse.Namespace) -> int:
    launcher.revoke_logins()
    output.emit([("ok", "login", "every browser login ended; run `chassis start` to log in again")])
    return EXIT_OK


def _open(args: argparse.Namespace) -> int:
    if getattr(args, "app", False):
        return launcher.launch(args.root, None, browser=args.browser)
    return launcher.open_running(args.root, browser=args.browser)


#: The label column of ``chassis doctor``: fixed so rows printed one at a time still line up.
DOCTOR_LABEL_WIDTH = len("login")


def _git_identity_row() -> tuple[str, str, str]:
    """The commit identity git will use here, read from the current folder (a repo's own counts)."""
    values: list[str] = []
    for key in ("user.name", "user.email"):
        try:
            done = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [resolve_executable("git"), "config", "--get", key],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            return ("warn", "git", "git is not installed")
        except subprocess.TimeoutExpired:
            return ("warn", "git", "git did not answer")
        values.append(done.stdout.strip() if done.returncode == 0 else "")
    name, email = values
    if name and email:
        # The name only: the email is the person's, and a doctor line is shared.
        return ("ok", "git", f"git commits as {name}")
    return ("warn", "git", "no git identity: set git config --global user.name and user.email")


def _doctor(_args: argparse.Namespace) -> int:
    from .connections.login import login_of, login_row
    from .engines.harnesses import load_harnesses

    progress = output.Progress()
    rows: list[tuple[str, str, str]] = []
    terminal = output.is_tty()
    code = EXIT_OK

    def checked(row: tuple[str, str, str]) -> None:
        # On a terminal each row appears as soon as it is ready, under the progress line it
        # replaces; piped, the output stays one block at the end, as it always was.
        progress.clear()
        rows.append(row)
        if terminal:
            output.emit([row], label_width=DOCTOR_LABEL_WIDTH)

    progress.step("checking the app…")
    if not appwindow.available():
        checked(("ok", "app", "not installed: chassis opens in your browser"))
    else:
        row = appcheck.preflight()
        checked(row or ("ok", "app", "ready to open in its own window"))
        code = EXIT_OK if row is None else EXIT_ERROR
    progress.step("checking git…")
    checked(_git_identity_row())
    inotify_row = inotify.row()
    if inotify_row is not None:
        progress.step("checking inotify…")
        checked(inotify_row)
    for harness in load_harnesses().list():
        if harness.verified and not harness.missing():
            progress.step(f"checking {harness.label}…")
            checked(login_row(harness, login_of(harness)))
    progress.clear()
    if not terminal:
        output.emit(rows)
    return code


def _connection_probe(args: argparse.Namespace) -> int:
    from .connections.probe import main as probe_main

    return probe_main(args.action)


def _mem(args: argparse.Namespace) -> int:
    if args.action in MEM_COMMANDS:
        return memcli.run(args)
    action = {
        "mcp": memory.mem_mcp,
        "push": memory.mem_push,
        "export": memory.mem_export,
        "backups": memory.mem_backups,
        "restore": memory.mem_restore,
        "check": memory.memory_check,
    }.get(args.action)
    if action is None:
        output.emit(
            [
                (
                    "warn",
                    "mem",
                    "choose one: "
                    + ", ".join(
                        [*MEM_COMMANDS, "push", "export", "backups", "restore", "check", "mcp"]
                    ),
                )
            ]
        )
        return EXIT_USAGE
    return action(args)


def _todo(args: argparse.Namespace) -> int:
    if args.action not in TODO_COMMANDS:
        output.emit([("warn", "todo", "choose one: " + ", ".join(TODO_COMMANDS))])
        return EXIT_USAGE
    return memcli.run(args)


def _spec(args: argparse.Namespace) -> int:
    if args.action != "archive":
        output.emit([("warn", "spec", "choose one: archive")])
        return EXIT_USAGE
    return spec.spec_archive(args)


# Looked up by name at call time, so a test can replace a command.
_HANDLERS: dict[str, Handler] = {
    "start": lambda args: server.start(args),
    "restart": lambda args: server.restart(args),
    "serve": lambda args: server.serve_foreground(args.port, args.log),
    "status": lambda args: server.status(args),
    "stop": lambda args: launcher.stop(force=args.force),
    "token": _token,
    "doctor": _doctor,
    "open": _open,
    "sessions": lambda args: sessions.run(args),
    "desktop": lambda args: misc.desktop(args),
    "key-helper": lambda args: misc.key_helper(args.connection_id),
    "provider-probe": _connection_probe,
    "window": lambda args: appwindow.run(args.url, private=args.private, login=args.login),
    "init": lambda args: project.init(args),
    "mem": _mem,
    "todo": _todo,
    "spec": _spec,
    "worktrees": lambda args: worktrees.run(args),
    "context": lambda args: context.run(args),
    "purge": lambda args: purge.run(args),
    "deinit": lambda args: project.deinit(discover_root(args.root), args.yes),
}


def _run(args: argparse.Namespace) -> int:
    handler = _HANDLERS.get(args.command)
    if handler is None:
        output.emit([("error", "cli", f"unknown command {args.command!r}")])
        return EXIT_USAGE
    return handler(args)


__all__ = [
    "DEFAULT_PORT",
    "EXIT_ERROR",
    "EXIT_NOT_RUNNING",
    "EXIT_OK",
    "EXIT_USAGE",
    "LOG_LEVELS",
    "common",
    "main",
    "parse_args",
]


if __name__ == "__main__":
    raise SystemExit(main())
