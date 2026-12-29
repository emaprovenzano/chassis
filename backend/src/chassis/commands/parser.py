"""The argument parser of ``chassis``: commands, options and the hidden aliases."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..core import userdirs

COMMANDS = (
    "start", "launch", "serve", "stop", "restart", "status", "open", "sessions",
    "mem", "memory", "todo", "spec", "worktrees", "context", "token", "init", "deinit", "desktop",
    "purge", "doctor",
    "key-helper", "provider-probe", "window",
)  # fmt: skip
#: Old names kept working for one release; they are not in the help.
HIDDEN_ALIASES = ("launch", "memory")
DEFAULT_PORT = userdirs.DEFAULT_PORT
LOG_LEVELS = userdirs.LOG_LEVELS
FORCE_HELP = "close the sessions that are working, forcibly, instead of refusing to stop"
ROOT_HELP = "project root (default: CHASSIS_ROOT, else discovered from the current directory)"
#: 0 ok, 1 error, 2 usage or discovery, 3 the server is not running.


def _window_options(parser: argparse.ArgumentParser) -> None:
    """The chassis app is the default; ``--browser`` opens the browser instead."""
    parser.add_argument(
        "--browser",
        action="store_true",
        help="open the browser instead of the chassis app (the default with the 'app' extra)",
    )
    # The old desktop launcher runs `chassis open --app`: a no-op now, the window is the default.
    parser.add_argument("--app", action="store_true", help=argparse.SUPPRESS)


def _start_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    parser.add_argument("--port", type=int, default=None, help="port, if the server must start")
    _window_options(parser)
    parser.add_argument("--no-browser", action="store_true", help="do not open anything")
    parser.add_argument(
        "--no-build", action="store_true", help="never rebuild the UI, even from a checkout"
    )
    parser.add_argument(
        "--log",
        "-l",
        choices=LOG_LEVELS,
        default=None,
        help=(
            "how much server.log keeps: quiet (warnings only), info (default), verbose (every "
            "request, tool call and transition); kept in config.toml"
        ),
    )
    parser.add_argument(
        "-v",
        action="store_const",
        const="verbose",
        dest="log",
        help="same as --log verbose",
    )


def _mem_group(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser], name: str, *, hidden: bool
) -> None:
    mem = subparsers.add_parser(
        name, help=argparse.SUPPRESS if hidden else "project and user memory"
    )
    actions = mem.add_subparsers(
        dest="action",
        metavar="{list,read,search,write,str-replace,append,forget,note,push,export,backups,restore,check,mcp}",
    )
    _tool_commands(actions, MEM_COMMANDS)
    push = actions.add_parser("push", help="push the memory repos to their git remotes")
    push.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    scope = push.add_mutually_exclusive_group()
    scope.add_argument("--user", action="store_true", help="only the user memory")
    scope.add_argument("--project", action="store_true", help="only this project's memory")
    export = actions.add_parser("export", help="write every memory into one backup file (.bundle)")
    export.add_argument("file", type=Path, help="the file to write (replaced when it exists)")
    backups = actions.add_parser("backups", help="list the memories in a backup repository or file")
    backups.add_argument("source", help="a git address or a .bundle file")
    restore = actions.add_parser(
        "restore", help="restore memories from a backup repository or file; never overwrites"
    )
    restore.add_argument("source", help="a git address or a .bundle file")
    what = restore.add_mutually_exclusive_group()
    what.add_argument("--all", action="store_true", help="the user memory and every project")
    restore.add_argument(
        "--user", action="store_true", help="the user memory (chassis's own files are replaced)"
    )
    restore.add_argument(
        "--confirm",
        action="store_true",
        help="replace a user memory that has content of its own (kept as a before-import branch)",
    )
    restore.add_argument(
        "--project",
        action="append",
        metavar="ID",
        help="a project's memory, offered first when the project is added (repeatable)",
    )
    check = actions.add_parser("check", help="read-only checks of the memory files")
    check.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    check.add_argument("--scope", choices=("user", "project"), default=None)
    mcp = actions.add_parser("mcp", help="run the chassis-mem MCP server on stdio")
    mcp.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    mcp.add_argument(
        "--meta-dir",
        type=Path,
        default=None,
        help="the project's .chassis folder (default: the discovered project's)",
    )
    mcp.add_argument(
        "--staging",
        type=Path,
        default=None,
        help="staging queue database (default: staging.sqlite in the project state folder)",
    )


#: name -> (help, [(argument names, argparse keywords)]) of the shell commands that mirror the
#: memory and todo tools. Argument names are the tools' own; ``-`` as a text reads stdin.
_SCOPE = (("--scope",), {"choices": ("project", "user"), "default": None})
_VERSION = (("--version",), {"required": True, "help": "file version, from `read`"})
_TEXT = {"help": "text, or - to read it from stdin"}
MEM_COMMANDS: dict[str, tuple[str, list[tuple[tuple[str, ...], dict[str, Any]]]]] = {
    "list": ("list the memory files", [_SCOPE]),
    "read": ("read a memory file (prints its version)", [(("path",), {}), _SCOPE]),
    "search": (
        "search the memory",
        [(("query",), {}), (("--limit",), {"type": int, "default": None}), _SCOPE],
    ),
    "write": (
        "replace a file, or create it (content from stdin when omitted; write English)",
        [
            (("path",), {}),
            (("content",), {"nargs": "?", **_TEXT}),
            (("--version",), {"default": None, "help": "required for an existing file"}),
            _SCOPE,
        ],
    ),
    "str-replace": (
        "replace one unique occurrence of OLD with NEW (write English)",
        [(("path",), {}), (("old",), _TEXT), (("new",), _TEXT), _VERSION, _SCOPE],
    ),
    "append": (
        "append one fact line to a file (write English)",
        [(("path",), {}), (("line",), _TEXT), _VERSION, _SCOPE],
    ),
    "forget": (
        "remove the one line containing LINE_MATCH",
        [(("path",), {}), (("line_match",), _TEXT), _VERSION, _SCOPE],
    ),
    "note": (
        "queue a memory note for the user to review",
        [
            (("text",), _TEXT),
            (("--kind",), {"choices": ("remember", "update", "forget"), "default": None}),
            (("--target",), {"default": None}),
        ],
    ),
}
TODO_COMMANDS: dict[str, tuple[str, list[tuple[tuple[str, ...], dict[str, Any]]]]] = {
    "list": (
        "where are we: doing, next, latest done",
        [
            (("--limit",), {"type": int, "default": None}),
            (("--done-limit",), {"type": int, "default": None, "dest": "done_limit"}),
        ],
    ),
    "add": (
        "add a todo",
        [
            (("id",), {}),
            (("text",), _TEXT),
            (("--priority",), {"type": int, "choices": (1, 2, 3), "default": None}),
            (("--status",), {"choices": ("next", "doing"), "default": None}),
            (("--see",), {"default": None}),
        ],
    ),
    "move": (
        "move a todo to next, doing or done",
        [(("id",), {}), (("status",), {"choices": ("next", "doing", "done")})],
    ),
    "prio": (
        "change the priority of an open todo",
        [(("id",), {}), (("priority",), {"type": int, "choices": (1, 2, 3)})],
    ),
}


def _tool_commands(
    actions: argparse._SubParsersAction[argparse.ArgumentParser],
    table: dict[str, tuple[str, list[tuple[tuple[str, ...], dict[str, Any]]]]],
) -> None:
    for name, (help_text, arguments) in table.items():
        command = actions.add_parser(name, help=help_text)
        command.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
        command.add_argument("--json", action="store_true", help="machine-readable output")
        for names, keywords in arguments:
            command.add_argument(*names, **keywords)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chassis",
        description="Local web workbench over agent CLIs (Claude Code, OpenCode).",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="command")

    start = subparsers.add_parser(
        "start", help="start the server if needed and open the project (the default command)"
    )
    _start_options(start)
    launch = subparsers.add_parser("launch", help=argparse.SUPPRESS)  # hidden alias of start
    _start_options(launch)
    restart = subparsers.add_parser("restart", help="stop the server and start it again")
    _start_options(restart)
    restart.add_argument("--force", action="store_true", help=FORCE_HELP)

    serve = subparsers.add_parser("serve", help="run the server in the foreground")
    serve.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"port (default: server.port in config.toml, else {DEFAULT_PORT}; 0 = any free port)",
    )
    serve.add_argument(
        "--log",
        "-l",
        choices=LOG_LEVELS,
        default=None,
        help=(
            "how much server.log keeps: quiet (warnings only), info (default), verbose (every "
            "request, tool call and transition); default: server.log_level in config.toml"
        ),
    )
    serve.add_argument(
        "-v",
        action="store_const",
        const="verbose",
        dest="log",
        help="same as --log verbose",
    )
    status = subparsers.add_parser("status", help="server, projects and sessions")
    status.add_argument("--json", action="store_true", help="machine-readable output")
    stop = subparsers.add_parser("stop", help="stop the server (nothing to stop is not an error)")
    stop.add_argument("--force", action="store_true", help=FORCE_HELP)
    open_ = subparsers.add_parser("open", help="open the running instance of the project")
    open_.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    _window_options(open_)

    sessions = subparsers.add_parser("sessions", help="what chassis started, and how to close it")
    sessions.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    sessions.add_argument("--all", action="store_true", help="every registered project")
    sessions.add_argument("--json", action="store_true", help="machine-readable output")
    session_actions = sessions.add_subparsers(dest="action", metavar="{close}")
    close = session_actions.add_parser("close", help="close sessions")
    close.add_argument("id", nargs="?", default=None, help="run id")
    close.add_argument("--stale", action="store_true", help="every stale and orphan session")
    close.add_argument(
        "--all", action="store_true", help="every session, in every registered project"
    )
    close.add_argument("--yes", action="store_true", help="do not ask before --all")
    close.add_argument("--dry-run", action="store_true", help="say what would be closed")
    close.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    close.add_argument("--json", action="store_true", help="machine-readable output")

    _mem_group(subparsers, "mem", hidden=False)
    _mem_group(subparsers, "memory", hidden=True)  # hidden alias of the whole mem group

    todo = subparsers.add_parser("todo", help="the project's todo board")
    _tool_commands(
        todo.add_subparsers(dest="action", metavar="{list,add,move,prio}"), TODO_COMMANDS
    )

    spec = subparsers.add_parser("spec", help="task specs of the project")
    spec_actions = spec.add_subparsers(dest="action", metavar="{archive}")
    archive = spec_actions.add_parser("archive", help="move a finished spec to specs/archive/")
    archive.add_argument("id", help="spec id, e.g. S-00070")
    archive.add_argument("--root", type=Path, default=None, help=ROOT_HELP)

    worktrees = subparsers.add_parser(
        "worktrees", help="the worktrees of a project, with their size and state"
    )
    worktrees_scope = worktrees.add_mutually_exclusive_group()
    worktrees_scope.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    worktrees_scope.add_argument("--all", action="store_true", help="every registered project")
    worktrees.add_argument("--json", action="store_true", help="machine-readable output")
    worktrees_actions = worktrees.add_subparsers(dest="action", metavar="{remove}")
    worktrees_remove = worktrees_actions.add_parser("remove", help="remove the worktrees of a spec")
    worktrees_remove.add_argument("id", help="spec id, e.g. S-00001")
    worktrees_remove.add_argument("--root", type=Path, default=argparse.SUPPRESS, help=ROOT_HELP)

    context = subparsers.add_parser(
        "context", help="gather the AI context a project already has into .chassis/"
    )
    context.add_argument("action", choices=("scan", "plan", "apply"))
    context.add_argument("path", nargs="?", type=Path, default=None, help="project (default: .)")
    context.add_argument("--all", action="store_true", help="also the sources already dealt with")
    context.add_argument(
        "--source", action="append", default=[], metavar="PATH",
        help="also read this file or folder (markdown and text); repeatable, kept for later runs",
    )  # fmt: skip
    context.add_argument("--yes", action="store_true", help="do not ask before calling the model")

    token = subparsers.add_parser(
        "token",
        help="sign out everywhere: end every browser login and replace the server token",
    )
    token.add_argument("--reset", action="store_true", required=True, help="confirm the reset")
    init = subparsers.add_parser(
        "init", help="set a folder up as a chassis project (or repair an existing one)"
    )
    init.add_argument("path", nargs="?", type=Path, default=None, help="folder (default: .)")
    init.add_argument(
        "--root", type=Path, default=None, help="the same folder, named as for every command"
    )
    init.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    init.add_argument("--yes", action="store_true", help="apply without asking")
    deinit = subparsers.add_parser(
        "deinit", help="remove what init added; keep the .chassis folder"
    )
    deinit.add_argument("--root", type=Path, default=None, help=ROOT_HELP)
    deinit.add_argument("--yes", action="store_true", help="apply without asking")
    purge = subparsers.add_parser(
        "purge", help="remove everything chassis wrote on this machine (config, memory, projects)"
    )
    purge.add_argument("--dry-run", action="store_true", help="list what would go, delete nothing")
    purge.add_argument(
        "--yes", action="store_true", help="skip the prompt (only when every memory is backed up)"
    )
    purge.add_argument(
        "--force",
        action="store_true",
        help=FORCE_HELP + "; with --yes also accepts memories that are not backed up",
    )
    desktop = subparsers.add_parser("desktop", help="add or remove the desktop launcher (Linux)")
    desktop.add_argument("action", choices=("install", "uninstall"))
    subparsers.add_parser("doctor", help="check that the chassis app can start here")
    # Run by Claude Code itself (apiKeyHelper), never by hand: it prints the key and nothing else.
    helper = subparsers.add_parser("key-helper", help=argparse.SUPPRESS)
    helper.add_argument("connection_id", help="the connection whose key to print")
    # A short-lived child: the only thing besides Claude Code to resolve a key.
    probe = subparsers.add_parser("provider-probe", help=argparse.SUPPRESS)
    probe.add_argument("action", choices=("models", "test", "status", "balance", "harness"))
    # The window process of ``chassis open --app``: run by chassis itself, never by hand.
    window = subparsers.add_parser("window", help=argparse.SUPPRESS)
    window.add_argument("url", help="the chassis URL to show")
    window.add_argument("--private", action="store_true", help="no storage: an extra window")
    window.add_argument("--login", action="store_true", help="sign in with a code made here")
    _hide_from_help(subparsers, (*HIDDEN_ALIASES, "key-helper", "provider-probe", "window"))
    return parser


def _hide_from_help(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser], names: Sequence[str]
) -> None:
    """Keep hidden aliases out of the command list: argparse prints SUPPRESS literally."""
    hidden = set(names)
    kept = [item for item in subparsers._choices_actions if item.dest not in hidden]
    subparsers._choices_actions = kept


def canonical(args: argparse.Namespace) -> argparse.Namespace:
    """Turn a hidden alias into the command it stands for."""
    command = args.command
    if command == "launch":
        args.command = "start"
    elif command == "memory":
        args.command = "mem"
    if args.command == "sessions" and getattr(args, "action", None) == "close":
        args.apply = not getattr(args, "dry_run", False)
    return args
