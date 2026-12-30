"""An MCP server (``mcp`` 2.3.0) over the chassis tool registry.

Same registration code for the stdio ``chassis-mem`` server and the per-session HTTP endpoint that
ACP agents use: the tools, their arguments and their payloads are one implementation.
"""

from __future__ import annotations

import functools
import json
import sqlite3
import time
from collections.abc import Callable
from typing import Any, NotRequired, TypedDict, cast

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

from ..core import logs
from ..memory.service import SEARCH_LIMIT, StoreError
from ..memory.todo import DEFAULT_LIMIT
from .registry import ALWAYS_LOADED, STDIO_SERVER_NAME, ToolContext, Tools, tools_for


def reply(payload: Any, *, error: bool = False) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        is_error=error,
    )


class AskedOption(TypedDict):
    """One option of a question the agent asks the user."""

    label: str
    description: NotRequired[str]


class AskedQuestion(TypedDict):
    """One question the agent asks the user."""

    question: str
    header: str
    options: list[AskedOption]
    multiple: NotRequired[bool]


MAX_LOG_KEYS = 24


def _session_of(resolve: Any) -> str | None:
    try:
        return cast(str | None, resolve().session_id)
    except Exception:
        return None


def _log_call(
    name: str, session: str | None, started: float, arguments: dict[str, Any], result: Any
) -> None:
    duration = int((time.perf_counter() - started) * 1000)
    is_error = bool(getattr(result, "is_error", False))
    logs.event(
        "mcp",
        "tool.call",
        session=session,
        tool=name,
        duration_ms=duration,
        is_error="yes" if is_error else "no",
    )
    size = 0
    content = getattr(result, "content", None) or []
    if content:
        size = len(getattr(content[0], "text", "") or "")
    logs.event(
        "mcp",
        "tool.call",
        session=session,
        level=logs.AI_SUPP,
        tool=name,
        args=",".join(sorted(arguments)[:MAX_LOG_KEYS]) or "-",
        result_chars=size,
    )


def instrument(name: str, resolve: Any, fn: Any) -> Any:
    """Wrap one tool so every call logs one line (and the values never do)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        session = _session_of(resolve)
        try:
            result = fn(*args, **kwargs)
        except BaseException:
            logs.event(
                "mcp",
                "tool.call",
                session=session,
                tool=name,
                is_error="yes",
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        _log_call(name, session, started, dict(kwargs), result)
        return result

    return wrapper


def instrument_async(name: str, resolve: Any, fn: Any) -> Any:
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        session = _session_of(resolve)
        try:
            result = await fn(*args, **kwargs)
        except BaseException:
            logs.event(
                "mcp",
                "tool.call",
                session=session,
                tool=name,
                is_error="yes",
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        _log_call(name, session, started, dict(kwargs), result)
        return result

    return wrapper


def run_tool(fn: Any, *args: Any, **kwargs: Any) -> CallToolResult:
    """Run a memory handler and turn its exceptions into ``is_error`` payloads, as before."""
    try:
        return reply(fn(*args, **kwargs))
    except StoreError as exc:
        return reply(exc.payload(), error=True)
    except (OSError, sqlite3.Error):
        return reply({"error": "io_error"}, error=True)


class ListingServer(MCPServer):
    """An MCP server that tells *on_list* whenever a client lists its tools."""

    def __init__(self, *args: Any, on_list: Callable[[], None] | None = None, **kwargs: Any):
        self._on_list = on_list
        super().__init__(*args, **kwargs)

    async def _handle_list_tools(self, ctx: Any, params: Any) -> Any:
        if self._on_list is not None:
            self._on_list()
        return await super()._handle_list_tools(ctx, params)


def build_server(
    resolve: Callable[[], ToolContext],
    *,
    name: str = STDIO_SERVER_NAME,
    instructions: str | None = None,
    allowed: set[str] | None = None,
    on_list: Callable[[], None] | None = None,
) -> MCPServer:
    """An MCP server whose tools resolve their context per call (one static tool list).

    The stdio server passes a constant resolver; the HTTP endpoint passes one that reads the
    session the bearer token authenticated (and fails closed when there is none).
    """
    server = ListingServer(name, instructions=instructions, on_list=on_list)
    names = set(allowed) if allowed is not None else set(tools_for(resolve()))
    if "mem_read" in names:
        register_memory_tools(server, resolve, names)
        register_todo_tools(server, resolve, names)
    if names & {
        "send_message",
        "close_channel",
        "ask_user",
        "checkpoint",
        "report_done",
        "close_worker",
        "set_title",
        "list_project_leads",
    }:
        register_channel_tools(server, resolve, names)
    return server


def build_server_for_context(
    ctx: ToolContext, *, name: str = STDIO_SERVER_NAME, instructions: str | None = None
) -> MCPServer:
    return build_server(lambda: ctx, name=name, instructions=instructions)


def register_memory_tools(
    server: MCPServer, resolve: Callable[[], ToolContext], allowed: set[str]
) -> None:
    """The memory/todo tools with the same typed signatures the stdio server always had."""

    def add(fn: Any, name: str) -> None:
        if name in allowed:
            server.add_tool(
                instrument(name, resolve, fn),
                name=name,
                structured_output=False,
                meta={"anthropic/alwaysLoad": True} if name in ALWAYS_LOADED else None,
            )

    def mem_list(scope: str | None = None) -> CallToolResult:
        """List memory files of both scopes (project, user): scope, path, group, name,
        description, updated, size, version. Pass scope to list one."""
        return run_tool(Tools(resolve()).mem_list, scope)

    def mem_read(path: str, scope: str = "project") -> CallToolResult:
        """Read a memory file; returns path, version (sha256), frontmatter and body.

        path is relative to the memory folder (areas/x.md, todo.md), context files are
        context/<file>; a leading memory/ is accepted.
        """
        return run_tool(Tools(resolve()).mem_read, path, scope)

    def mem_search(
        query: str, limit: int = SEARCH_LIMIT, scope: str | None = None
    ) -> CallToolResult:
        """Search both scopes (or one); each hit carries its scope."""
        return run_tool(Tools(resolve()).mem_search, query, limit, scope)

    def mem_write(
        path: str, content: str, version: str | None = None, scope: str = "project"
    ) -> CallToolResult:
        """Replace a file. New file: omit version. Existing: version required.

        Write the content in English whatever language the user speaks.
        scope="user" applies at once in a trusted project (the user can undo it in History); in
        a restricted one it queues a proposal the user confirms.
        path is relative to the memory folder (areas/x.md, todo.md), context files are
        context/<file>; a leading memory/ is accepted.
        """
        return run_tool(Tools(resolve()).mem_write, path, content, version, scope)

    def mem_str_replace(
        path: str, old: str, new: str, version: str, scope: str = "project"
    ) -> CallToolResult:
        """Replace one unique exact occurrence of old with new.

        Write new in English whatever language the user speaks.
        Fact lines end with [stated], [accepted YYYY-MM-DD] or (log:YYYY-MM-DD).
        scope="user" applies at once in a trusted project (the user can undo it in History); in
        a restricted one it queues a proposal the user confirms.
        path is relative to the memory folder (areas/x.md, todo.md), context files are
        context/<file>; a leading memory/ is accepted.
        """
        return run_tool(Tools(resolve()).mem_str_replace, path, old, new, version, scope)

    def mem_append(
        path: str,
        line: str,
        version: str | None = None,
        scope: str = "project",
        section: str | None = None,
    ) -> CallToolResult:
        """Append one fact line at the end of a section: `section` names a `## ` heading of the
        file (default: the last section). `version` is optional for an append.

        Write the line in English whatever language the user speaks.
        Fact lines end with [stated], [accepted YYYY-MM-DD] or (log:YYYY-MM-DD).
        scope="user" applies at once in a trusted project (the user can undo it in History); in
        a restricted one it queues a proposal the user confirms.
        path is relative to the memory folder (areas/x.md, todo.md), context files are
        context/<file>; a leading memory/ is accepted.
        """
        return run_tool(Tools(resolve()).mem_append, path, line, version, scope, section)

    def mem_forget(
        path: str, line_match: str, version: str, scope: str = "project"
    ) -> CallToolResult:
        """Remove the single line containing line_match.

        scope="user" applies at once in a trusted project (the user can undo it in History); in
        a restricted one it queues a proposal the user confirms.
        path is relative to the memory folder (areas/x.md, todo.md), context files are
        context/<file>; a leading memory/ is accepted.
        """
        return run_tool(Tools(resolve()).mem_forget, path, line_match, version, scope)

    def mem_note(text: str, kind: str = "remember", target: str | None = None) -> CallToolResult:
        """Save a memory note (remember|update|forget). It is applied at once: to its target file,
        to the todo board (Next, P2) when the target is todo.md, or to the inbox file when it names
        no existing file. A line without a tag gets (log:<today>). The user sees it in History and
        can undo it. When the memory refuses the note, the answer carries the error and the note
        waits in the queue."""
        return run_tool(Tools(resolve()).mem_note, text, kind, target)

    def mem_pending() -> CallToolResult:
        """List queued notes the user has not handled: id, kind, text, target, created_at."""
        return run_tool(Tools(resolve()).mem_pending)

    def spec_archive(id: str) -> CallToolResult:
        """Archive a finished spec (`T-NNN`): spec and notes move to specs/archive/YYYY-MM/.
        The spec's worktrees are removed and its branch stays."""
        return run_tool(Tools(resolve()).spec_archive, id)

    add(mem_list, "mem_list")
    add(mem_read, "mem_read")
    add(mem_search, "mem_search")
    add(mem_write, "mem_write")
    add(mem_str_replace, "mem_str_replace")
    add(mem_append, "mem_append")
    add(mem_forget, "mem_forget")
    add(mem_note, "mem_note")
    add(mem_pending, "mem_pending")
    add(spec_archive, "spec_archive")


def register_todo_tools(
    server: MCPServer, resolve: Callable[[], ToolContext], allowed: set[str]
) -> None:
    """The todo board tools."""

    def add(fn: Any, name: str) -> None:
        if name in allowed:
            server.add_tool(
                instrument(name, resolve, fn),
                name=name,
                structured_output=False,
                meta={"anthropic/alwaysLoad": True} if name in ALWAYS_LOADED else None,
            )

    def todo_list(limit: int = DEFAULT_LIMIT, done_limit: int = DEFAULT_LIMIT) -> CallToolResult:
        """Where are we: doing, top `limit` of next, latest done, git state of the project repos."""
        return run_tool(Tools(resolve()).todo_list, limit, done_limit)

    def todo_add(
        text: str, id: str = "", priority: int = 2, status: str = "next", see: str = ""
    ) -> CallToolResult:
        """Add a todo (priority 1-3, status next|doing); `see` points to the area, spec or doc;
        `id` is made from the text when omitted."""
        return run_tool(Tools(resolve()).todo_add, text, id, priority, status, see)

    def todo_move(id: str, status: str) -> CallToolResult:
        """Move a todo to next, doing or done (done is final; newest first, last 10 kept)."""
        return run_tool(Tools(resolve()).todo_move, id, status)

    def todo_prio(id: str, priority: int) -> CallToolResult:
        """Change the priority (1 highest, 3 lowest) of an open todo."""
        return run_tool(Tools(resolve()).todo_prio, id, priority)

    add(todo_list, "todo_list")
    add(todo_add, "todo_add")
    add(todo_move, "todo_move")
    add(todo_prio, "todo_prio")


def register_channel_tools(
    server: MCPServer, resolve: Callable[[], ToolContext], allowed: set[str]
) -> None:
    """Channels between sessions and the checkpoint gate."""

    def add(fn: Any, name: str) -> None:
        if name in allowed:
            server.add_tool(
                fn,
                name=name,
                structured_output=False,
                meta={"anthropic/alwaysLoad": True} if name in ALWAYS_LOADED else None,
            )

    async def list_sessions() -> CallToolResult:
        """List the open sessions of the project: id, title, kind, connection/model and busy."""
        outcome = await Tools(resolve()).list_sessions()
        return reply(outcome.payload, error=outcome.is_error)

    async def list_connections() -> CallToolResult:
        """The connections you can delegate to: their ids, the models each offers with their ids
        and efforts, the defaults, and `refused_here` when this project cannot use one. Use these
        ids in send_message."""
        outcome = await Tools(resolve()).list_connections()
        return reply(outcome.payload, error=outcome.is_error)

    async def list_project_leads() -> CallToolResult:
        """The other projects of this machine and their open leads: project id and name, session id, title, busy. `session` is null when no lead is open there: ask the user to open one. You can only exchange messages with them, never change their project."""  # noqa: E501
        outcome = await Tools(resolve()).list_project_leads()
        return reply(outcome.payload, error=outcome.is_error)

    async def send_message(to: str | dict[str, Any], text: str) -> CallToolResult:
        """Send a message to another session, a channel, or a new one.

        `to` is a session id, a channel id, or
        {"new": {"kind", "spec", "title", "connection", "model", "effort"}}; it may also be
        {"project": id, "session": id}, ids from `list_project_leads`.
        `title` is the feature's title. `spec` starts the worker in its worktree and names it
        after the spec. `connection` and `model` are ids, never display names;
        leave both out to use your own. Read the ids with list_connections; a wrong id is refused
        with the list of valid ones. The first message of a pair opens a draft the user must
        approve with Send; a new worker is a normal session.
        """
        outcome = await Tools(resolve()).send_message(to, text)
        return reply(outcome.payload, error=outcome.is_error)

    async def close_channel(channel: str, reason: str = "") -> CallToolResult:
        """Close a channel of this session; pending messages are dropped (kept in the history)."""
        outcome = await Tools(resolve()).close_channel(channel, reason)
        return reply(outcome.payload, error=outcome.is_error)

    async def ask_user(questions: list[AskedQuestion]) -> CallToolResult:
        """Ask the user to choose. Use it only for a decision that is theirs and that you cannot settle from the request or the code. Put the option you recommend first and say why in its description. Do not add an 'Other' option: the user can always answer in words. Then end your turn: the answer is the user's next message. 1 to 4 questions; header: a tab name of at most 24 characters; 2 to 6 options with different labels of at most 80 characters; multiple: true when more than one can be chosen."""  # noqa: E501
        outcome = await Tools(resolve()).ask_user(questions)
        return reply(outcome.payload, error=outcome.is_error)

    async def set_title(title: str) -> CallToolResult:
        """Name this conversation: 3 to 6 words that say what it is about, in the user's language. Call it once, as soon as you understand the first request, and again only if the subject changes. A title the user typed is kept."""  # noqa: E501
        outcome = await Tools(resolve()).set_title(title)
        return reply(outcome.payload, error=outcome.is_error)

    async def report_done(text: str) -> CallToolResult:
        """Your final report: the job is finished. Send it to the session that opened you.

        One line per item (short lists allowed), `none` when there is nothing:
        STATUS: done | partial | blocked
        BRANCH: branch and commits (short hash and subject)
        FILES: created or changed paths
        TESTS: every command run with its numbers; for a fix, the test seen failing before it
        DEVIATIONS: what differs from the spec and why
        NOT VERIFIED: what was not checked, and why
        MEMORY: facts worth remembering, one per line
        QUESTIONS: open doubts

        Do nothing else after this call: the lead checks the result, then closes you or tells
        you what is missing. The lead records the MEMORY lines.
        """
        outcome = await Tools(resolve()).report_done(text)
        return reply(outcome.payload, error=outcome.is_error)

    async def close_worker(session: str, reason: str = "") -> CallToolResult:
        """Close a worker you opened, after you checked its result.

        Its engine stops, its session is finished and the channel to it closes. Only the session
        that opened the worker can close it.
        """
        outcome = await Tools(resolve()).close_worker(session, reason)
        return reply(outcome.payload, error=outcome.is_error)

    async def checkpoint(number: int, summary: str, spec: str = "") -> CallToolResult:
        """Run the project checks of the spec's repos where they are on the spec's branch.

        ``spec``: your spec, as ``S-00040``, ``S-00040.md`` or its path under specs/. chassis reads
        its repos and branch and finds the worktree of each repo on that branch. Sequential, one
        command at a time, 600 s each. Returns pass/fail per command and the last output line; a
        failure is returned as an error so it can be fixed.
        """
        outcome = await Tools(resolve()).checkpoint(number, summary, spec)
        return reply(outcome.payload, error=outcome.is_error)

    add(
        instrument_async("list_sessions", resolve, list_sessions),
        "list_sessions",
    )
    add(
        instrument_async("list_connections", resolve, list_connections),
        "list_connections",
    )
    add(
        instrument_async("send_message", resolve, send_message),
        "send_message",
    )
    add(
        instrument_async("close_channel", resolve, close_channel),
        "close_channel",
    )
    add(
        instrument_async("ask_user", resolve, ask_user),
        "ask_user",
    )
    add(
        instrument_async("set_title", resolve, set_title),
        "set_title",
    )
    add(
        instrument_async("list_project_leads", resolve, list_project_leads),
        "list_project_leads",
    )
    add(
        instrument_async("report_done", resolve, report_done),
        "report_done",
    )
    add(
        instrument_async("close_worker", resolve, close_worker),
        "close_worker",
    )
    add(
        instrument_async("checkpoint", resolve, checkpoint),
        "checkpoint",
    )
