"""The scope an "Always allow" of one permission request covers.

chassis is the only one that remembers "always", and it remembers exactly the scope the card
showed: one command, one host, one tool on this project's files, one tool. An agent is never
sent its own ``allow_always`` option (``acp/permissions.py``), so its wider scope never applies.
"""

from __future__ import annotations

import json
import os
import shlex
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from ..acp import fields
from ..engines.guard import ACP_PATH_FIELDS, ACP_WRITE_KINDS, acp_resolve_path

ScopeKind = Literal["command", "host", "project_files", "tool"]

#: The characters that let one shell command run another: such a command has no exact scope.
SHELL_META = frozenset(";&|$`<>(){}\\\n\r")

#: The kinds whose paths an "always" covers, when all of them are inside the project.
PATH_KINDS = frozenset({"read", "search", "edit"})
#: Kinds that always get a card, like the programs below.
ALWAYS_ASK_KINDS = frozenset({"delete", "move", "switch_mode"})

#: Deletions, network and privilege always get a card: never a "Consenti sempre".
ALWAYS_ASK_PROGRAMS = frozenset(
    {"rm", "rmdir", "sudo", "su", "curl", "wget", "ssh", "scp", "rsync", "nc", "ncat"}
)
#: Programs that run the command in their arguments: what runs is not the first word.
WRAPPERS = frozenset(
    {
        "env",
        "command",
        "exec",
        "builtin",
        "eval",
        "nohup",
        "setsid",
        "timeout",
        "time",
        "nice",
        "ionice",
        "stdbuf",
        "xargs",
        "doas",
        "pkexec",
        "busybox",
        "sh",
        "bash",
        "dash",
        "zsh",
        "fish",
        "ksh",
    }
)
#: Tools that run a script of the agent's: their name says nothing about what runs.
SCRIPT_TOOLS = frozenset({"execute"})
#: The ``find`` actions that delete or run a program.
FIND_ACTIONS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir"})

#: The input keys of the file-changing tools of Claude Code and OpenCode; any other key may name
#: a second path, so it gets a card.
FILE_INPUT_FIELDS = frozenset(
    {
        *ACP_PATH_FIELDS,
        "content",
        "old_string",
        "new_string",
        "replace_all",
        "oldString",
        "newString",
        "replaceAll",
        "edits",
        "new_source",
        "cell_id",
        "cell_type",
        "edit_mode",
        "offset",
        "limit",
    }
)
EDIT_ITEM_FIELDS = frozenset(
    {"old_string", "new_string", "replace_all", "oldString", "newString", "replaceAll"}
)


@dataclass(frozen=True)
class AlwaysScope:
    """What one "Always allow" covers: *value* is what the card shows, *key* what is remembered."""

    kind: ScopeKind
    value: str
    key: str


def always_scope(
    tool_name: str | None,
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    cwd: Path,
) -> AlwaysScope | None:
    """The scope an "Always allow" of this request would cover; None when it may not be offered."""
    mcp = fields.wrapped_mcp_call(tool_name, tool_input)
    if mcp is not None:
        server, tool, _arguments = mcp
        return AlwaysScope("tool", f"{server} · {tool}", f"mcp:{server}:{tool}")
    kind = request_kind(tool_name, tool_call)
    if kind == "execute":
        return _command_scope(tool_input, cwd)
    if kind == "fetch":
        return _host_scope(tool_input)
    if kind in PATH_KINDS:
        return _paths_scope(kind, tool_name, tool_call, tool_input, cwd)
    if kind in ALWAYS_ASK_KINDS:
        return None
    return _tool_scope(tool_name)


def request_kind(tool_name: str | None, tool_call: dict[str, Any] | None) -> str:
    """The request's ACP kind, else the one its tool name implies."""
    kind = (tool_call or {}).get("kind")
    if isinstance(kind, str):
        return kind
    name = (tool_name or "").lower()
    if name == "bash":
        return "execute"
    if name in {"webfetch", "fetch"}:
        return "fetch"
    return "other"


def _command_scope(tool_input: dict[str, Any] | None, cwd: Path) -> AlwaysScope | None:
    if not isinstance(tool_input, dict):
        return None
    command = fields.command_of(tool_input)
    if command is None:
        return None
    argv = _argv(command)
    if argv is None:
        return None
    program = os.path.basename(argv[0])
    if program in ALWAYS_ASK_PROGRAMS or program in WRAPPERS or "=" in program:
        return None
    if program == "git" and "push" in argv[1:]:
        return None
    if program == "find" and not FIND_ACTIONS.isdisjoint(argv[1:]):
        return None
    cwd_ok, cwd_value = fields.cwd_of(tool_input)
    if not cwd_ok or not inside_project(cwd_value, cwd):
        return None
    if not paths_inside(argv[1:], cwd):
        return None
    if isinstance(command, str):
        stripped = command.strip()
        if _has_shell_meta(stripped):
            return None
        return _in_folder(stripped, stripped, cwd_value, cwd)
    if any(_has_shell_meta(piece) for piece in command):
        return None
    return _in_folder(" ".join(command), json.dumps(command), cwd_value, cwd)


def _in_folder(shown: str, key: str, cwd_value: Any, cwd: Path) -> AlwaysScope:
    """The scope of one command in the folder it runs in, named when it is not the session's."""
    root = Path(os.path.realpath(cwd))
    folder = acp_resolve_path(cwd_value, cwd) if isinstance(cwd_value, str) else root
    if folder == root:
        return AlwaysScope("command", shown, f"command:{key}")
    relative = folder.relative_to(root).as_posix()
    return AlwaysScope("command", f"{shown} · {relative}", f"command@{relative}:{key}")


def _allowed_paths(cwd: Path, roots: Iterable[Path]) -> tuple[Path, ...]:
    paths = [Path(os.path.realpath(cwd))]
    for root in roots:
        resolved = Path(os.path.realpath(root))
        if resolved not in paths:
            paths.append(resolved)
    return tuple(paths)


def inside_project(cwd_value: Any, cwd: Path, roots: Iterable[Path] = ()) -> bool:
    """Whether a ``cwd`` value runs inside *cwd* or one of *roots* (absent: yes)."""
    if cwd_value is None:
        return True
    if not isinstance(cwd_value, str):
        return False
    allowed = _allowed_paths(cwd, roots)
    resolved = acp_resolve_path(cwd_value, cwd)
    return any(resolved.is_relative_to(root) for root in allowed)


def paths_inside(args: list[str], cwd: Path, roots: Iterable[Path] = ()) -> bool:
    """Every path-like argument resolves inside *cwd* or one of *roots*; else asks."""
    allowed = _allowed_paths(cwd, roots)
    for arg in args:
        if arg.startswith("-"):
            if "=" not in arg:
                continue
            value = arg.split("=", 1)[1]
        else:
            value = arg
        # `.*` can match `..` in some shells, so a glob from the parent asks.
        if any(char in value for char in "*?[") and value.startswith((".", "/", "~")):
            return False
        resolved = acp_resolve_path(value, cwd)
        if not any(resolved.is_relative_to(root) for root in allowed):
            return False
    return True


def _host_scope(tool_input: dict[str, Any] | None) -> AlwaysScope | None:
    if not isinstance(tool_input, dict):
        return None
    url = tool_input.get("url")
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    value = f"{parts.scheme}://{parts.hostname.lower()}" + (f":{port}" if port is not None else "")
    return AlwaysScope("host", value, f"host:{value}")


def _paths_scope(
    kind: str,
    tool_name: str | None,
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    cwd: Path,
) -> AlwaysScope | None:
    if not tool_name:
        return None
    raw_paths = request_paths(tool_call, tool_input)
    if not raw_paths:
        return None
    if kind in ACP_WRITE_KINDS and not _known_file_input(tool_input):
        return None
    root = Path(os.path.realpath(cwd))
    if any(not acp_resolve_path(raw, cwd).is_relative_to(root) for raw in raw_paths):
        return None
    return AlwaysScope("project_files", tool_name, f"files:{kind}:{tool_name}")


def _known_file_input(tool_input: dict[str, Any] | None) -> bool:
    """Whether every key of this file-changing input is one chassis understands."""
    if not isinstance(tool_input, dict):
        return True
    if any(key not in FILE_INPUT_FIELDS for key in tool_input):
        return False
    if "edits" in tool_input:
        edits = tool_input["edits"]
        if not isinstance(edits, list):
            return False
        if any(
            not isinstance(item, dict) or any(key not in EDIT_ITEM_FIELDS for key in item)
            for item in edits
        ):
            return False
    return True


def request_paths(tool_call: dict[str, Any] | None, tool_input: dict[str, Any] | None) -> list[str]:
    paths: list[str] = []
    locations = (tool_call or {}).get("locations")
    if isinstance(locations, list):
        paths.extend(
            item["path"]
            for item in locations
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"]
        )
    if isinstance(tool_input, dict):
        paths.extend(
            value
            for field in ACP_PATH_FIELDS
            if isinstance(value := tool_input.get(field), str) and value
        )
    return paths


def _tool_scope(tool_name: str | None) -> AlwaysScope | None:
    if not tool_name or tool_name == "tool" or tool_name in SCRIPT_TOOLS:
        return None
    return AlwaysScope("tool", tool_name, f"tool:{tool_name}")


def _argv(command: str | list[str]) -> list[str] | None:
    """The words of *command*; ``None`` when they cannot be read (no "always" then)."""
    if isinstance(command, list):
        return command or None
    try:
        return shlex.split(command) or None
    except ValueError:
        return None


def _has_shell_meta(piece: str) -> bool:
    return any(char in SHELL_META for char in piece)
