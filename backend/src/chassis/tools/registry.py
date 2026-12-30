"""One registry for the chassis tools, bound to a session context.

The handlers live here once, behind :class:`Tools`, and serve every transport (stdio
``chassis-mem``, the in-process SDK server ``chassis`` until B, MCP over HTTP loopback).

What changes per transport is only the shape of the reply and the transport; payloads, tool names,
arguments and errors stay the same.
"""

from __future__ import annotations

import inspect
import os
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.discovery import state_dir_for
from ..memory import review, specs
from ..memory.history import LOCK_FILE
from ..memory.service import SEARCH_LIMIT, MemoryFiles, StoreError, open_store
from ..memory.staging import StagingQueue
from ..memory.todo import DEFAULT_LIMIT, TodoBoard, item_id
from ..memory.usermem import UserMemory
from ..runs import spec_cleanup
from ..runs.schemas import QuestionItem, QuestionOption

#: The stdio server of sessions opened outside chassis (`chassis init` writes it into .mcp.json /
#: opencode.json) and the HTTP server of sessions chassis launches: never both in one session.
STDIO_SERVER_NAME = "chassis-mem"
HTTP_SERVER_NAME = "chassis"
REASONING = "reasoning"
WORKER = "worker"
SCOPES = ("project", "user")
MEM_TOOLS = frozenset(
    {
        "mem_list",
        "mem_read",
        "mem_search",
        "mem_write",
        "mem_str_replace",
        "mem_append",
        "mem_forget",
        "mem_note",
        "mem_pending",
        "spec_archive",
        "todo_list",
        "todo_add",
        "todo_move",
        "todo_prio",
    }
)
#: A worker reads memory and the todo list. It never writes memory: what is worth keeping goes in
#: its report, and the lead records it.
WORKER_TOOLS = frozenset({"mem_list", "mem_read", "mem_search", "todo_list"})
#: Channels between sessions, for both kinds.
CHANNEL_TOOLS = frozenset({"list_sessions", "list_connections", "send_message", "close_channel"})
#: The question the agent asks the user, for both kinds.
QUESTION_TOOLS = frozenset({"ask_user"})
#: Checkpoint gates, worker sessions only.
CHECKPOINT_TOOLS = frozenset({"checkpoint"})
#: The end of a job: a worker reports it is done, the orchestrator closes the worker.
REPORT_TOOLS = frozenset({"report_done"})
CLOSE_TOOLS = frozenset({"close_worker"})
#: Naming a lead conversation: lead sessions only.
TITLE_TOOLS = frozenset({"set_title"})
#: Leads of other projects: lead sessions of a multi-project server only.
PROJECT_TOOLS = frozenset({"list_project_leads"})
#: Every tool the HTTP server registers, whichever the session kind (the spec and todo tools
#: included): what an agent that wraps MCP calls in a tool of its own names as ``ToolName``.
HTTP_TOOL_NAMES: frozenset[str] = (
    MEM_TOOLS
    | WORKER_TOOLS
    | CHANNEL_TOOLS
    | QUESTION_TOOLS
    | CHECKPOINT_TOOLS
    | REPORT_TOOLS
    | CLOSE_TOOLS
    | TITLE_TOOLS
    | PROJECT_TOOLS
)
#: The channel tools and the memory and todo tools: Claude Code deferred
#: them behind tool search, and then refused a call whose schema it had not loaded.
ALWAYS_LOADED = frozenset(
    {
        "list_sessions",
        "send_message",
        "list_connections",
        "ask_user",
        "set_title",
        "list_project_leads",
        "mem_read",
        "mem_write",
        "mem_append",
        "mem_str_replace",
        "mem_forget",
        "mem_note",
        "todo_list",
        "todo_add",
        "todo_move",
        "todo_prio",
    }
)


@dataclass(frozen=True)
class ToolOutcome:
    """What a tool answers: a JSON payload, and whether it is an error."""

    payload: Any
    is_error: bool = False


def error(message: str) -> ToolOutcome:
    return ToolOutcome({"error": message}, is_error=True)


MAX_QUESTIONS = 4
QUESTION_MAX = 500
HEADER_MAX = 24
OPTIONS_MIN = 2
OPTIONS_MAX = 6
LABEL_MAX = 80
DESCRIPTION_MAX = 200
ASKED_NEXT = "End your turn now. The answer is the user's next message."


_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f]+")


def _without_controls(text: str) -> str:
    """Control characters become one space; surrounding spaces go."""
    return _CONTROLS.sub(" ", text).strip()


def _question_text(value: Any, field: str, *, minimum: int, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    text = _without_controls(value)
    if len(text) < minimum or len(text) > maximum:
        raise ValueError(f"{field} must be {minimum} to {maximum} characters")
    return text


def _parse_questions(raw: Any) -> list[QuestionItem]:
    """Validate the ``ask_user`` argument; errors name the field that is wrong."""
    if not isinstance(raw, list):
        raise ValueError("questions must be a list")
    if not 1 <= len(raw) <= MAX_QUESTIONS:
        raise ValueError(f"questions must have 1 to {MAX_QUESTIONS} items")
    questions: list[QuestionItem] = []
    for index, item in enumerate(raw):
        where = f"questions[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object")
        question = _question_text(
            item.get("question"), f"{where}.question", minimum=1, maximum=QUESTION_MAX
        )
        header = _question_text(
            item.get("header"), f"{where}.header", minimum=1, maximum=HEADER_MAX
        )
        options_raw = item.get("options")
        if not isinstance(options_raw, list):
            raise ValueError(f"{where}.options must be a list")
        if not OPTIONS_MIN <= len(options_raw) <= OPTIONS_MAX:
            raise ValueError(f"{where}.options must have {OPTIONS_MIN} to {OPTIONS_MAX} items")
        options: list[QuestionOption] = []
        labels: set[str] = set()
        for option_index, option in enumerate(options_raw):
            at = f"{where}.options[{option_index}]"
            if not isinstance(option, dict):
                raise ValueError(f"{at} must be an object")
            label = _question_text(option.get("label"), f"{at}.label", minimum=1, maximum=LABEL_MAX)
            if label in labels:
                raise ValueError(f"{at}.label must be different from the other labels")
            labels.add(label)
            description: str | None = None
            if option.get("description") is not None:
                description = _question_text(
                    option["description"],
                    f"{at}.description",
                    minimum=0,
                    maximum=DESCRIPTION_MAX,
                )
            options.append(QuestionOption(label=label, description=description))
        multiple = item.get("multiple", False)
        if not isinstance(multiple, bool):
            raise ValueError(f"{where}.multiple must be true or false")
        questions.append(
            QuestionItem(question=question, header=header, options=options, multiple=multiple)
        )
    return questions


@dataclass(frozen=True)
class ToolContext:
    """Everything a tool may touch, for one session (or for the stdio server, one project)."""

    session_id: str | None = None
    #: The connection id of the session (provenance of its memory commits).
    provider: str | None = None
    #: Which tools: ``reasoning`` gets memory + todo, ``worker`` memory and todo read.
    kind: str | None = None
    #: Memory and todo.
    meta_dir: Path | None = None
    staging: StagingQueue | None = None
    store: MemoryFiles | None = None
    user: UserMemory | None = None
    board: TodoBoard | None = None
    root: Path | None = None
    #: Whether the project is Trusted, asked at each call; ``None`` = no information.
    trusted: Callable[[], bool] | None = None
    #: Channels and checkpoint gates: the service objects, duck-typed to avoid a cycle.
    channels: Any = None
    project_channels: Any = None
    gates: Any = None


HARNESS_ENV = "CHASSIS_HARNESS"
#: What chassis puts in the env of a session it launches, for the shell CLI: the server endpoint of
#: the tools, the session's own token and its kind.
CLI_URL_ENV = "CHASSIS_CLI_URL"
CLI_TOKEN_ENV = "CHASSIS_CLI_TOKEN"
CLI_KIND_ENV = "CHASSIS_CLI_KIND"


def provenance(
    session_id: str | None,
    kind: str | None,
    provider: str | None,
    harness: str | None = None,
) -> dict[str, str]:
    """The commit trailers of a context: a chassis session, or an outside caller.

    An outside caller is the stdio server of a harness (``CHASSIS_HARNESS``) or, when *harness*
    is given, the shell CLI (``external/cli``).
    """
    if session_id:
        trailers = {"Chassis-Session": session_id}
        if kind:
            trailers["Chassis-Kind"] = kind
        if provider:
            trailers["Chassis-Provider"] = provider
        return trailers
    harness = harness or os.environ.get(HARNESS_ENV, "").strip() or "unknown"
    return {"Chassis-Source": f"external/{harness}"}


def default_staging_path(meta_dir: Path) -> Path:
    return state_dir_for(None, Path(meta_dir)) / "staging.sqlite"


def memory_context(
    meta_dir: Path,
    staging_path: Path | None = None,
    root: Path | None = None,
    user: UserMemory | None = None,
    session_id: str | None = None,
    kind: str | None = None,
    provider: str | None = None,
    harness: str | None = None,
) -> ToolContext:
    """The memory/todo part of a context (a store, its staging queue and the todo board)."""
    staging = StagingQueue(staging_path or default_staging_path(meta_dir))
    store, board = open_store(
        meta_dir,
        staging.db_path.parent / LOCK_FILE,
        root,
        provenance(session_id, kind, provider, harness),
    )
    return ToolContext(
        session_id=session_id,
        provider=provider,
        kind=kind,
        meta_dir=Path(meta_dir),
        staging=staging,
        store=store,
        user=user,
        board=board,
        root=root,
    )


def merge(base: ToolContext, **changes: Any) -> ToolContext:
    """A copy of *base* with some fields replaced."""
    from dataclasses import replace

    return replace(base, **changes)


class Tools:
    """The tool handlers, bound to one context."""

    def __init__(self, ctx: ToolContext) -> None:
        self.ctx = ctx

    # -- memory and todo (sync; raise StoreError/OSError like the stdio server) --------

    def _store(self) -> MemoryFiles:
        if self.ctx.store is None:
            raise StoreError("io_error")
        return self.ctx.store

    def _staging(self) -> StagingQueue:
        if self.ctx.staging is None:
            raise StoreError("io_error")
        return self.ctx.staging

    def _board(self) -> TodoBoard:
        if self.ctx.board is None:
            raise StoreError("io_error")
        return self.ctx.board

    def pick(self, scope: str | None) -> MemoryFiles:
        if scope in (None, "project"):
            return self._store()
        if scope == "user" and self.ctx.user is not None:
            return self.ctx.user.store
        raise StoreError("bad_scope", allowed=list(SCOPES))

    def listing(self, scope: str | None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if scope in (None, "project"):
            out += _tagged(self._store().list(), "project")
        if scope in (None, "user") and self.ctx.user is not None:
            out += _tagged(self.ctx.user.store.list(), "user")
        if scope not in (None, *SCOPES):
            raise StoreError("bad_scope", allowed=list(SCOPES))
        return out

    def search(self, query: str, limit: int, scope: str | None) -> list[dict[str, Any]]:
        if scope not in (None, *SCOPES):
            raise StoreError("bad_scope", allowed=list(SCOPES))
        hits: list[dict[str, Any]] = []
        if scope in (None, "project"):
            hits += _tagged(self._store().search(query, limit), "project")
        if scope in (None, "user") and self.ctx.user is not None:
            room = limit - len(hits) if scope is None else limit
            hits += _tagged(self.ctx.user.store.search(query, room), "user")
        return hits[:limit]

    def change(
        self, tool: str, path: str, args: dict[str, Any], version: str | None, scope: str
    ) -> dict[str, Any]:
        if scope == "user":
            if self.ctx.user is None:
                raise StoreError("bad_scope", allowed=["project"])
            trusted = self.ctx.trusted
            if trusted is not None and trusted():
                # From a Trusted project the user memory applies at once, with the
                # same rules the proposal checks (both go through the store's own plan).
                result = self.ctx.user.store.apply(
                    tool,
                    path,
                    args,
                    version,
                    trailers={
                        **provenance(self.ctx.session_id, self.ctx.kind, self.ctx.provider),
                        "Chassis-Source": "session",
                    },
                )
                return {**result, "status": "applied"}
            return self.ctx.user.propose(tool, path, args, version, self.ctx.session_id)
        return self.pick(scope).apply(tool, path, args, version)

    def mem_list(self, scope: str | None = None) -> list[dict[str, Any]]:
        return self.listing(scope)

    def mem_read(self, path: str, scope: str = "project") -> dict[str, Any]:
        return self.pick(scope).read(path)

    def mem_search(
        self, query: str, limit: int = SEARCH_LIMIT, scope: str | None = None
    ) -> list[dict[str, Any]]:
        return self.search(query, limit, scope)

    def mem_write(
        self, path: str, content: str, version: str | None = None, scope: str = "project"
    ) -> dict[str, Any]:
        return self.change("write", path, {"content": content}, version, scope)

    def mem_str_replace(
        self, path: str, old: str, new: str, version: str, scope: str = "project"
    ) -> dict[str, Any]:
        return self.change("str_replace", path, {"old": old, "new": new}, version, scope)

    def mem_append(
        self,
        path: str,
        line: str,
        version: str | None = None,
        scope: str = "project",
        section: str | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {"line": line}
        if section is not None:
            args["section"] = section
        return self.change("append", path, args, version, scope)

    def mem_forget(
        self, path: str, line_match: str, version: str, scope: str = "project"
    ) -> dict[str, Any]:
        return self.change("forget", path, {"line_match": line_match}, version, scope)

    def mem_note(
        self, text: str, kind: str = "remember", target: str | None = None
    ) -> dict[str, Any]:
        note_id = self._staging().add(
            text, kind, target, source="mcp", session_id=self.ctx.session_id
        )
        ctx = self.ctx
        if (
            ctx.meta_dir is not None
            and ctx.store is not None
            and ctx.staging is not None
            and ctx.session_id
        ):
            # The note of a session applies at once, like an extraction note.
            stack = review.Notes(ctx.meta_dir, ctx.store, ctx.staging)
            result = review.apply_extraction(
                stack, ctx.session_id, [note_id], ctx.provider or "", kind="note"
            )
            status = (
                "applied"
                if note_id in result["applied"]
                else "duplicate"
                if note_id in result["duplicates"]
                else "queued"
            )
            answer: dict[str, Any] = {"id": note_id, "status": status}
            error = result.get("errors", {}).get(note_id)
            if status == "queued" and error:
                answer["error"] = error
            return answer
        return {"id": note_id, "status": "queued"}

    def mem_pending(self) -> list[dict[str, Any]]:
        keys = ("id", "kind", "text", "target", "created_at")
        return [{k: n[k] for k in keys} for n in self._staging().pending()]

    def spec_archive(self, id: str) -> dict[str, Any]:
        """Archive a finished spec of the project's meta (reasoning sessions only)."""
        if self.ctx.meta_dir is None:
            raise StoreError("io_error")
        root = self.ctx.root or Path(self.ctx.meta_dir).resolve().parent
        try:
            return dict(spec_cleanup.finish_spec(root, self.ctx.meta_dir, id))
        except specs.SpecError as exc:
            raise StoreError("spec_archive", detail=str(exc)) from exc

    def todo_list(
        self, limit: int = DEFAULT_LIMIT, done_limit: int = DEFAULT_LIMIT
    ) -> dict[str, Any]:
        return self._board().list(limit, done_limit)

    def todo_add(
        self, text: str, id: str = "", priority: int = 2, status: str = "next", see: str = ""
    ) -> dict[str, Any]:
        board = self._board()
        if not id:
            listed = board.list(limit=10**6, done_limit=10**6)
            taken = {item["id"] for key in ("doing", "next", "done") for item in listed[key]}
            id = item_id(text, taken.__contains__)
        return board.add(id, text, priority, status, see)

    def todo_move(self, id: str, status: str) -> dict[str, Any]:
        return self._board().move(id, status)

    def todo_prio(self, id: str, priority: int) -> dict[str, Any]:
        return self._board().prio(id, priority)

    # -- channels and checkpoint gates --------------------------

    def _channels(self) -> Any:
        if self.ctx.channels is None:
            raise _ServiceError("channels are not available")
        return self.ctx.channels

    def _project_channels(self) -> Any:
        if self.ctx.project_channels is None:
            raise _ServiceError("channels to other projects are not available")
        return self.ctx.project_channels

    def _uses_project_channels(self, to: Any) -> bool:
        if self.ctx.project_channels is None:
            return False
        if isinstance(to, dict):
            if "project" in to:
                return True
            channel = to.get("channel")
            return isinstance(channel, str) and channel.startswith("cx-")
        return isinstance(to, str) and to.strip().startswith("cx-")

    async def list_sessions(self) -> ToolOutcome:
        try:
            return ToolOutcome(self._channels().list_sessions(self.ctx.session_id))
        except _ServiceError as exc:
            return error(str(exc))
        except Exception as exc:  # a channel failure must not break the turn
            return error(str(exc) or exc.__class__.__name__)

    async def list_connections(self) -> ToolOutcome:
        try:
            return ToolOutcome(self._channels().list_connections(self.ctx.session_id))
        except _ServiceError as exc:
            return error(str(exc))
        except Exception as exc:  # a channel failure must not break the turn
            return error(str(exc) or exc.__class__.__name__)

    async def list_project_leads(self) -> ToolOutcome:
        try:
            return ToolOutcome(
                await self._project_channels().list_project_leads(self.ctx.session_id or "")
            )
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def send_message(self, to: Any, text: str) -> ToolOutcome:
        try:
            service = (
                self._project_channels() if self._uses_project_channels(to) else self._channels()
            )
            return ToolOutcome(await service.send_message(self.ctx.session_id or "", to, text))
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def close_channel(self, channel: str, reason: str = "") -> ToolOutcome:
        try:
            service = (
                self._project_channels()
                if self.ctx.project_channels is not None and str(channel).startswith("cx-")
                else self._channels()
            )
            return ToolOutcome(
                await service.close_channel_tool(self.ctx.session_id or "", channel, reason or None)
            )
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def ask_user(self, questions: Any) -> ToolOutcome:
        try:
            parsed = _parse_questions(questions)
        except ValueError as exc:
            return error(str(exc))
        if self.ctx.channels is None:
            return error("questions are not available in this session")
        session_id = self.ctx.session_id or ""
        try:
            service = self._channels()
            if self.ctx.kind == WORKER and service.has_lead(session_id):
                return error("you work for a lead: ask it with send_message")
            await service.ask_user(session_id, parsed)
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)
        return ToolOutcome({"status": "asked", "next": ASKED_NEXT})

    async def set_title(self, title: str) -> ToolOutcome:
        try:
            return ToolOutcome(await self._channels().set_title(self.ctx.session_id or "", title))
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def report_done(self, text: str) -> ToolOutcome:
        try:
            return ToolOutcome(await self._channels().report_done(self.ctx.session_id or "", text))
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def close_worker(self, session: str, reason: str = "") -> ToolOutcome:
        try:
            return ToolOutcome(
                await self._channels().close_worker(
                    self.ctx.session_id or "", session, reason or None
                )
            )
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)

    async def checkpoint(self, number: int, summary: str, spec: str = "") -> ToolOutcome:
        gates = self.ctx.gates
        if gates is None:
            return error("checkpoint is unavailable in this session")
        try:
            gate = await gates.run(
                self.ctx.session_id or "", int(number), str(summary or ""), str(spec or "")
            )
        except Exception as exc:
            return error(str(exc) or exc.__class__.__name__)
        return ToolOutcome(gate, is_error=not bool(gate.get("ok")))


class _ServiceError(RuntimeError):
    """A tool whose backing service is not wired in this context."""


#: The tools the shell CLI offers (``chassis mem …``, ``chassis todo …``): the synchronous ones.
CLI_TOOLS = frozenset(
    {
        "mem_list",
        "mem_read",
        "mem_search",
        "mem_write",
        "mem_str_replace",
        "mem_append",
        "mem_forget",
        "mem_note",
        "todo_list",
        "todo_add",
        "todo_move",
        "todo_prio",
    }
)


def cli_commands(kind: str | None) -> list[str]:
    """The shell commands (``chassis mem list`` …) of the tools a session kind may use."""
    allowed = MEM_TOOLS if kind in (None, REASONING) else WORKER_TOOLS
    commands = []
    for name in sorted(CLI_TOOLS & allowed):
        group, _, action = name.partition("_")
        commands.append(f"chassis {group} {action.replace('_', '-')}")
    return commands


def invoke(ctx: ToolContext, name: str, arguments: dict[str, Any]) -> ToolOutcome:
    """Run one memory or todo tool for *ctx* with the rules of the MCP tools (kind, store).

    The one entry of the shell CLI, in the server (a session's token) and in a local process.
    """
    if name not in CLI_TOOLS or name not in tools_for(ctx):
        return error(f"tool_not_available: {name}")
    fn = getattr(Tools(ctx), name)
    try:
        inspect.signature(fn).bind(**arguments)
    except TypeError as exc:
        return error(f"bad_arguments: {exc}")
    try:
        return ToolOutcome(fn(**arguments))
    except StoreError as exc:
        return ToolOutcome(exc.payload(), is_error=True)
    except (OSError, sqlite3.Error):
        return error("io_error")


def _tagged(items: list[dict[str, Any]], scope: str) -> list[dict[str, Any]]:
    return [{**item, "scope": scope} for item in items]


def tools_for(ctx: ToolContext) -> list[str]:
    """The tool names a context may use, by session kind."""
    names: list[str] = []
    if ctx.meta_dir is not None and ctx.store is not None:
        names += sorted(MEM_TOOLS if ctx.kind in (None, REASONING) else WORKER_TOOLS)
    if ctx.channels is not None:
        names += sorted(
            CHANNEL_TOOLS
            | QUESTION_TOOLS
            | (REPORT_TOOLS if ctx.kind == WORKER else CLOSE_TOOLS | TITLE_TOOLS)
        )
    if ctx.project_channels is not None and ctx.kind != WORKER:
        names += sorted(PROJECT_TOOLS)
    if ctx.gates is not None and ctx.kind == WORKER:
        names += sorted(CHECKPOINT_TOOLS)
    return names
