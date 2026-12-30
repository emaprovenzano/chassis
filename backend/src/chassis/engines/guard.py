"""Write guard: the files no session may edit, checked on every permission request an agent
raises."""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..tools.registry import HTTP_SERVER_NAME, HTTP_TOOL_NAMES, STDIO_SERVER_NAME

WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})


MEMORY_MESSAGE = (
    "Memory and context files (memory/, context/) are written through the chassis memory tools: "
    "mem_append, mem_str_replace, mem_forget, or mem_write for a new file. Call mem_read first "
    "to get the file version."
)


USER_MEMORY_MESSAGE = (
    "The user's memory is never written with file tools. Propose the change with a chassis memory "
    'tool and scope="user" (mem_append, mem_str_replace, mem_write, mem_forget): the user '
    "confirms it in the Memory tab queue."
)


OTHER_PROJECT_MESSAGE = (
    "That file belongs to another chassis project. A session never changes another project: "
    "tell the user what should change there."
)

#: What the guard refused; the UI translates it from the code.
MEMORY_FILES = "memory_files"
USER_MEMORY = "user_memory"
OTHER_PROJECT = "other_project"


@dataclass(frozen=True)
class Denial:
    """A refused write: *message* is for the agent and the logs, the rest for the UI."""

    code: str
    message: str
    #: The file, relative to the project when inside it.
    path: str


def _shown(path: Path, cwd: str | Path | None) -> str:
    """*path* relative to the project (*cwd*), else under ``~``, else absolute."""
    if cwd is not None:
        base = Path(os.path.realpath(cwd))
        if path.is_relative_to(base):
            return path.relative_to(base).as_posix()
    home = Path.home()
    if path.is_relative_to(home):
        return f"~/{path.relative_to(home).as_posix()}"
    return str(path)


#: Tool names ACP agents use for a write, next to the Claude ones.
ACP_WRITE_NAMES = WRITE_TOOLS | frozenset(
    {
        "edit",
        "write",
        "patch",
        "multiedit",
        "str_replace",
        "apply_patch",
        "create_file",
        "write_file",
        "notebook_edit",
    }
)
ACP_WRITE_KINDS = frozenset({"edit", "delete", "move"})
#: Kinds and names that never change a file: a path in their input is not a write.
ACP_READ_KINDS = frozenset({"read", "search", "fetch", "think", "switch_mode"})
ACP_READ_NAMES = frozenset({"read", "grep", "glob", "ls", "list", "view", "search", "notebookread"})
ACP_PATH_FIELDS = (
    "filePath",
    "file_path",
    "path",
    "notebook_path",
    "file",
    "target_file",
    "Path",
)


#: Input fields only a write has: with one of them the call changes a file, whatever its kind says.
ACP_CONTENT_FIELDS = frozenset(
    {"content", "new_string", "newString", "new_source", "edits", "patch", "patchText"}
)


#: The tools of chassis's own MCP servers (HTTP "chassis", stdio "chassis-mem"), by whole name:
#: Claude and Codex name a tool `mcp__<server>__<tool>`, OpenCode `<server>_<tool>`. The tool
#: server holds their rules; a `path` in their input is a memory path, not a file write.
CHASSIS_TOOLS = frozenset(
    form.format(server=server, name=name)
    for server in (HTTP_SERVER_NAME, STDIO_SERVER_NAME)
    for name in HTTP_TOOL_NAMES
    for form in ("mcp__{server}__{name}", "{server}_{name}")
)


def is_chassis_tool(name: object) -> bool:
    """Whether *name* is a tool of chassis's own MCP servers."""
    return isinstance(name, str) and name in CHASSIS_TOOLS


def acp_is_write(tool_call: dict[str, Any] | None, tool_input: dict[str, Any] | None) -> bool:
    """Whether an ACP permission request is a file write."""
    call = tool_call or {}
    if is_chassis_tool(call.get("name")):
        return False
    kind = call.get("kind")
    if isinstance(kind, str) and kind.lower() in ACP_WRITE_KINDS:
        return True
    name = call.get("name")
    if isinstance(name, str) and name.lower() in ACP_WRITE_NAMES:
        return True
    if isinstance(tool_input, dict) and not ACP_CONTENT_FIELDS.isdisjoint(tool_input):
        return True
    if isinstance(kind, str) and kind.lower() in ACP_READ_KINDS:
        return False
    if isinstance(name, str) and name.lower() in ACP_READ_NAMES:
        return False
    return isinstance(tool_input, dict) and any(
        isinstance(tool_input.get(field), str) for field in ACP_PATH_FIELDS
    )


def acp_write_path(
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    cwd: str | Path | None = None,
) -> Path | None:
    """The absolute path an ACP write targets, from the tool call's locations or its input."""
    raw: str | None = None
    locations = (tool_call or {}).get("locations")
    if isinstance(locations, list):
        raw = next(
            (
                item["path"]
                for item in locations
                if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"]
            ),
            None,
        )
    if raw is None and isinstance(tool_input, dict):
        raw = next(
            (
                tool_input[field]
                for field in ACP_PATH_FIELDS
                if isinstance(tool_input.get(field), str) and tool_input[field]
            ),
            None,
        )
    if raw is None:
        # An announced edit may carry its path only in the diff the card shows (Codex).
        content = (tool_call or {}).get("content")
        if isinstance(content, list):
            raw = next(
                (
                    item["path"]
                    for item in content
                    if isinstance(item, dict)
                    and item.get("type") == "diff"
                    and isinstance(item.get("path"), str)
                    and item["path"]
                ),
                None,
            )
    if raw is None:
        return None
    return acp_resolve_path(raw, cwd)


def acp_resolve_path(raw: str, cwd: str | Path | None = None) -> Path:
    """*raw* made absolute: relative to the project, ``~`` expanded, symlinks resolved."""
    base = Path(cwd) if cwd is not None else Path(".")
    return Path(os.path.realpath(os.path.join(str(base), os.path.expanduser(raw))))


def acp_denial(
    tool_call: dict[str, Any] | None,
    tool_input: dict[str, Any] | None,
    *,
    cwd: str | Path | None = None,
    protected: Iterable[Path] = (),
    user_memory: Path | None = None,
    other_projects: Iterable[Path] = (),
    own_roots: Iterable[Path] = (),
) -> Denial | None:
    """The refusal of a write an agent asks permission for, or ``None``.

    ``None`` when the request is not a write, when no path can be read (the user decides), or for
    any other path: a write outside the memory is left to the user's approval. The user's memory
    and the memory files under *protected* are refused for every session kind. A write inside
    another registered project is refused unless it is inside this session's own cwd or own roots.
    """
    if not acp_is_write(tool_call, tool_input):
        return None
    candidate = acp_write_path(tool_call, tool_input, cwd)
    if candidate is None:
        return None
    if user_memory is not None and candidate.is_relative_to(Path(os.path.realpath(user_memory))):
        return Denial(USER_MEMORY, USER_MEMORY_MESSAGE, _shown(candidate, cwd))
    # The memory files are protected for every session kind.
    if any(candidate.is_relative_to(Path(os.path.realpath(root))) for root in protected):
        return Denial(MEMORY_FILES, MEMORY_MESSAGE, _shown(candidate, cwd))
    own = [Path(os.path.realpath(path)) for path in (cwd, *own_roots) if path is not None]
    for root in other_projects:
        inside_other = candidate.is_relative_to(Path(os.path.realpath(root)))
        if inside_other and not any(candidate.is_relative_to(path) for path in own):
            return Denial(OTHER_PROJECT, OTHER_PROJECT_MESSAGE, _shown(candidate, cwd))
    return None
