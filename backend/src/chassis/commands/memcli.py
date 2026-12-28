"""``chassis mem list|read|…`` and ``chassis todo …``: the memory tools from a shell.

The same tools as the MCP ones (``tools/registry.py``), for an agent whose MCP tools are missing
or wrapped. Inside a chassis session the env names the server and the session's token: the call
goes to the server, so the kind rules and the provenance are the session's. With the server down a
session only reads. Outside a session the tool runs on the files through the store as
``external/cli``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..core.discovery import (
    NOT_A_PROJECT,
    DiscoveryError,
    discover_root,
    resolve_meta,
    state_dir_for,
)
from ..memory.usermem import UserMemory
from ..tools.registry import (
    CLI_KIND_ENV,
    CLI_TOKEN_ENV,
    CLI_URL_ENV,
    WORKER,
    ToolOutcome,
    invoke,
    memory_context,
)
from . import common

TIMEOUT_S = 60
#: Arguments that may be ``-``: the text is then read from stdin.
TEXT_ARGUMENTS = ("content", "old", "new", "line", "line_match", "text")
#: The tool arguments each command takes from the command line (``None`` is left out).
ARGUMENTS = (
    "path", "query", "limit", "scope", "content", "version", "old", "new", "line", "line_match",
    "text", "kind", "target", "id", "priority", "status", "see", "done_limit",
)  # fmt: skip


def tool_name(args: argparse.Namespace) -> str:
    prefix = "mem" if args.command in ("mem", "memory") else "todo"
    return f"{prefix}_{args.action.replace('-', '_')}"


def arguments_of(args: argparse.Namespace, tool: str) -> dict[str, Any]:
    """The tool's arguments from the parsed command line; ``-`` texts come from stdin."""
    found = {key: getattr(args, key) for key in ARGUMENTS if getattr(args, key, None) is not None}
    if tool == "mem_write" and "content" not in found:
        found["content"] = "-"
    for key in TEXT_ARGUMENTS:
        if found.get(key) == "-":
            found[key] = sys.stdin.read()
    if tool == "todo_list":  # the board's own names
        found = {k: v for k, v in found.items() if k in ("limit", "done_limit")}
    return found


def _remote(tool: str, arguments: dict[str, Any]) -> ToolOutcome | None:
    """The session's server answer, or ``None`` when there is no server to ask."""
    url, token = os.environ.get(CLI_URL_ENV), os.environ.get(CLI_TOKEN_ENV)
    if not url or not token:
        return None
    request = urllib.request.Request(
        url,
        data=json.dumps({"tool": tool, "arguments": arguments}).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT_S) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        return ToolOutcome({"error": f"the server answered {exc.code}"}, is_error=True)
    except (OSError, ValueError):
        return None
    return ToolOutcome(data.get("payload"), is_error=bool(data.get("is_error")))


def _local(root_flag: Path | None, tool: str, arguments: dict[str, Any]) -> ToolOutcome:
    root = discover_root(root_flag)
    meta = resolve_meta(root)
    if meta is None:
        raise DiscoveryError(NOT_A_PROJECT)
    # A session whose server went away only reads: nobody can say what it may write.
    in_session = any(os.environ.get(name) for name in (CLI_KIND_ENV, CLI_URL_ENV, CLI_TOKEN_ENV))
    ctx = memory_context(
        meta,
        state_dir_for(root, meta) / "staging.sqlite",
        root,
        UserMemory.default(),
        kind=WORKER if in_session else None,
        harness="cli",
    )
    return invoke(ctx, tool, arguments)


def run(args: argparse.Namespace) -> int:
    tool = tool_name(args)
    arguments = arguments_of(args, tool)
    outcome = _remote(tool, arguments) or _local(args.root, tool, arguments)
    if args.json:
        print(json.dumps(outcome.payload, ensure_ascii=False))
    elif outcome.is_error:
        print(f"error: {render_error(outcome.payload)}", file=sys.stderr)
    else:
        print(render(tool, outcome.payload))
    return common.EXIT_ERROR if outcome.is_error else common.EXIT_OK


def render_error(payload: Any) -> str:
    if not isinstance(payload, dict):
        return str(payload)
    extra = ", ".join(f"{k}={_scalar(v)}" for k, v in payload.items() if k != "error")
    return f"{payload.get('error')}" + (f" ({extra})" if extra else "")


def _scalar(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def render(tool: str, payload: Any) -> str:
    """Plain text for a person or a model: one line per item, the version of a file up front."""
    if tool == "mem_list":
        return (
            "\n".join(
                f"{i['scope']:<8}{i['path']}  [{i['updated'] or '-'}]  {i['description']}"
                for i in payload
            )
            or "no memory files"
        )
    if tool == "mem_search":
        return (
            "\n".join(f"{h['scope']:<8}{h['path']}:{h['line']}: {h['text']}" for h in payload)
            or "no matches"
        )
    if tool == "mem_read":
        return f"path: {payload['path']}\nversion: {payload['version']}\n\n{payload['body']}"
    if tool == "todo_list":
        return _board(payload)
    return "\n".join(f"{k}: {_scalar(v)}" for k, v in payload.items()) or "ok"


def _board(board: dict[str, Any]) -> str:
    def line(item: dict[str, Any]) -> str:
        head = f"[P{item['priority']}]" if "priority" in item else item.get("date", "")
        return f"  {head} {item['id']} {item['text']}"

    lines = ["doing:", *map(line, board["doing"])]
    lines += [f"next ({board['next_total']} in all):", *map(line, board["next"])]
    lines += ["done:", *map(line, board["done"])]
    return "\n".join(lines)
