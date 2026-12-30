"""Permission requests of one session: the pending cards, "always allow" and the answers.

``Approvals`` owns the pending requests and the always-allow memory. It does not know the
session: what it needs (the log, the live feed, the status refresh) is passed in.
"""

from __future__ import annotations

import asyncio
import os
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..acp import fields
from ..acp.permissions import option_for_decision, outcome_for_decision
from ..core import logs
from ..core.timeutil import now_iso
from ..engines.base import PermissionDecision, PermissionRequest
from ..engines.guard import acp_is_write, acp_resolve_path
from ..runs.redact import Redactor
from ..runs.tool_view import build_view
from ..tools.registry import HTTP_SERVER_NAME, HTTP_TOOL_NAMES
from .always_scope import (
    AlwaysScope,
    always_scope,
    known_file_input,
    request_kind,
    request_paths,
)
from .errors import ApprovalNotFound
from .own_commands import is_memory_command
from .read_only import is_read_only
from .schemas import ApprovalInfo

#: Every chassis tool never prompts: it is chassis's own code with its own checks.
#: Memory writes have Undo in History; `checkpoint` refuses Restricted projects
#: (`channels/gates.py`); a first message to a new session waits for Invia. Claude and Codex name
#: MCP tools `mcp__chassis__<name>`, OpenCode `chassis_<name>`.
CHASSIS_AUTO_ALLOWED = frozenset(
    form.format(server=HTTP_SERVER_NAME, name=name)
    for name in HTTP_TOOL_NAMES
    for form in ("mcp__{server}__{name}", "{server}_{name}")
)


def _chassis_tool(tool_name: str, tool_input: dict[str, Any]) -> str | None:
    """The chassis tool this request runs, in either name form or wrapped by the agent (agy)."""
    if tool_name in CHASSIS_AUTO_ALLOWED:
        return tool_name
    call = fields.wrapped_mcp_call(tool_name, tool_input)
    if call is None:
        return None
    server, tool, _arguments = call
    if server == HTTP_SERVER_NAME and tool in HTTP_TOOL_NAMES:
        return tool
    return None


def _only_reads(
    tool_name: str, tool_call: dict[str, Any] | None, tool_input: dict[str, Any]
) -> bool:
    """A call that says "read" may still name a write, a command or a tool of an MCP server."""
    if tool_name.startswith("mcp__") or fields.wrapped_mcp_call(tool_name, tool_input) is not None:
        return False
    call = {**(tool_call or {}), "name": tool_name}
    return fields.command_of(tool_input) is None and not acp_is_write(call, tool_input)


#: What the card offers when an engine sends a request without options.
DEFAULT_OPTIONS: tuple[dict[str, Any], ...] = (
    {"optionId": "allow", "name": "Approve", "kind": "allow_once"},
    {"optionId": "deny", "name": "Deny", "kind": "reject_once"},
    {"optionId": "allow_always", "name": "Always allow for this session", "kind": "allow_always"},
)

#: The chassis "always" option, appended when the agent offers none of its own and the request
#: has a scope. The agent is still answered with its ``allow_once``: this option is only the card's.
ALWAYS_OPTION: dict[str, Any] = next(
    option for option in DEFAULT_OPTIONS if option["kind"] == "allow_always"
)


@dataclass
class Approval:
    """A permission request waiting for a UI decision."""

    info: ApprovalInfo
    future: asyncio.Future[tuple[str, str | None]] = field(repr=False)
    #: ACP only: the options the agent offered (the answer must name one of them).
    options: tuple[dict[str, Any], ...] = ()
    #: What "Always allow" would cover; None when the card must not offer it.
    scope: AlwaysScope | None = None
    #: What the card showed the request was: a command, a path or a tool name.
    reference: str = ""


class Approvals:
    """The approval state of one session."""

    def __init__(
        self,
        *,
        session_id: str,
        redactor: Redactor,
        append_line: Callable[[dict[str, Any]], None],
        broadcast: Callable[[dict[str, Any]], None],
        refresh_status: Callable[[], Awaitable[None]],
        is_closed: Callable[[], bool],
        cwd: Path,
        trusted: Callable[[], bool],
        mode: Callable[[], str],
        own_roots: tuple[Path, ...] = (),
        on_denied: Callable[[str], None] | None = None,
        reviewed: Callable[[], bool] = lambda: False,
        attachments_root: Path | None = None,
    ) -> None:
        self._session_id = session_id
        self._redactor = redactor
        self._append_line = append_line
        self._broadcast = broadcast
        self._refresh_status = refresh_status
        self._is_closed = is_closed
        self._cwd = cwd
        self._trusted = trusted
        self._mode = mode
        self._own_roots = tuple(own_roots)
        self._on_denied = on_denied
        self._reviewed = reviewed
        self._attachments_root = attachments_root
        self._pending: dict[str, Approval] = {}
        self._started: dict[str, datetime] = {}
        #: The scopes "always" covers, and whether the project was Trusted when it was given.
        self._always: dict[str, bool] = {}

    def __bool__(self) -> bool:
        return bool(self._pending)

    def pending(self) -> list[ApprovalInfo]:
        """The pending approvals with secrets already masked."""
        result: list[ApprovalInfo] = []
        for approval in self._pending.values():
            safe = self._redactor.value(approval.info.model_dump(mode="json"))
            result.append(ApprovalInfo.model_validate(safe))
        return result

    async def resolve(self, approval_id: str, decision: str, message: str | None) -> None:
        approval = self._pending.get(approval_id)
        if approval is None or approval.future.done():
            raise ApprovalNotFound(approval_id)
        approval.future.set_result((decision, message))
        if decision == "deny" and self._on_denied is not None:
            self._on_denied(approval.reference)
        self._log_resolved(approval_id, approval, decision)

    def _log_resolved(self, approval_id: str, approval: Approval, decision: str) -> None:
        """The log line that ends a request card: a replay must never show it as pending."""
        self._append_line(
            {
                "source": "acp",
                "ts": now_iso(),
                "type": "permission_resolved",
                "permission": {
                    "approval_id": approval_id,
                    "outcome": outcome_for_decision(approval.options, decision),
                },
            }
        )

    def reject_all(self, message: str) -> None:
        for approval_id, approval in list(self._pending.items()):
            if not approval.future.done():
                approval.future.set_result(("deny", message))
                self._log_resolved(approval_id, approval, "deny")
        self._pending.clear()

    async def on_permission(self, request: PermissionRequest) -> PermissionDecision:
        tool_name = request.tool_name or "tool"
        tool_input = request.tool_input or {}
        self._log_request(request, tool_name, tool_input)
        scope = always_scope(request.tool_name, request.tool_call, request.tool_input, self._cwd)
        own_tool = _chassis_tool(tool_name, tool_input)
        if own_tool is not None:
            logs.event(
                "sessions",
                "approval.auto",
                level=logs.AI_SUPP,
                session=self._session_id,
                tool=own_tool,
                reason="chassis_tool",
            )
            return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        kind = request_kind(request.tool_name, request.tool_call)
        if kind == "execute" and is_memory_command(tool_input):
            logs.event(
                "sessions",
                "approval.auto",
                level=logs.AI_SUPP,
                session=self._session_id,
                tool=tool_name,
                reason="chassis_command",
            )
            return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        if self._mode() == "auto" and self._trusted():
            reason = None
            if not self._reviewed():
                reason = "auto_mode"
            elif self._own_edit(request, tool_input):
                reason = "auto_own_edit"
            if reason is not None:
                logs.event(
                    "sessions",
                    "approval.auto",
                    level=logs.AI_SUPP,
                    session=self._session_id,
                    tool=tool_name,
                    reason=reason,
                    ref=_short(self._redactor.value(_reference(request, tool_name, tool_input))),
                )
                return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        if (
            self._trusted()
            and kind in ("read", "search")
            and _only_reads(tool_name, request.tool_call, tool_input)
            and self._project_read(request.tool_call, tool_input)
        ):
            logs.event(
                "sessions",
                "approval.auto",
                level=logs.AI_SUPP,
                session=self._session_id,
                tool=tool_name,
                reason="project_read",
            )
            return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        if (
            kind == "execute"
            and self._trusted()
            and is_read_only(tool_input, self._cwd, self._own_roots)
        ):
            command = fields.command_of(tool_input)
            logs.event(
                "sessions",
                "approval.auto",
                level=logs.AI_SUPP,
                session=self._session_id,
                tool=tool_name,
                reason="read_only_command",
                command=self._redactor.text(
                    command if isinstance(command, str) else " ".join(command or [])
                ),
            )
            return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        if not self._trusted():
            # What was allowed for good in a Trusted project asks again.
            self._always = {key: given for key, given in self._always.items() if not given}
        if scope is not None and scope.key in self._always:
            logs.event(
                "sessions",
                "permission.always",
                session=self._session_id,
                tool=tool_name,
                scope=scope.kind,
            )
            return PermissionDecision(behavior="allow", updated_input=tool_input or None)
        if self._is_closed():
            return PermissionDecision(behavior="deny", message="session closed")

        approval_id = f"ap-{secrets.token_hex(4)}"
        info = ApprovalInfo(
            approval_id=approval_id,
            tool_name=tool_name,
            input=request.tool_input,
            tool_use_id=request.tool_use_id,
            created_at=now_iso(),
        )
        future: asyncio.Future[tuple[str, str | None]] = asyncio.get_running_loop().create_future()
        self._started[approval_id] = datetime.now(UTC)
        self._pending[approval_id] = Approval(
            info=info,
            future=future,
            options=_options(request, scope),
            scope=scope,
            reference=_short(self._redactor.value(_reference(request, tool_name, tool_input))),
        )
        self._append_line(self._request_line(request, approval_id, tool_name, scope))
        self._broadcast({"type": "approval", **info.model_dump(mode="json")})
        await self._refresh_status()

        try:
            decision, message = await future
        finally:
            self._pending.pop(approval_id, None)
        logs.event(
            "sessions",
            "permission.answer",
            session=self._session_id,
            tool=tool_name,
            path=_first_path(tool_input),
            decision=decision,
            latency_ms=_elapsed_ms(self._started.pop(approval_id, None)),
        )
        await self._refresh_status()
        return self._decision(request, decision, message, scope)

    def _own_edit(self, request: PermissionRequest, tool_input: dict[str, Any]) -> bool:
        """An edit whose every path is inside the session's own roots, attachments excluded."""
        if request_kind(request.tool_name, request.tool_call) != "edit":
            return False
        if not known_file_input(tool_input):
            return False
        raw_paths = request_paths(request.tool_call, tool_input)
        if not raw_paths or not self._own_roots:
            return False
        roots = [Path(os.path.realpath(root)) for root in self._own_roots]
        attachments = self._resolved_attachments_root()
        for raw in raw_paths:
            resolved = acp_resolve_path(raw, self._cwd)
            if not any(resolved.is_relative_to(root) for root in roots):
                return False
            if attachments is not None and resolved.is_relative_to(attachments):
                return False
        return True

    def _resolved_attachments_root(self) -> Path | None:
        root = self._attachments_root
        if root is None:
            expected = f"{self._session_id}.files"
            root = next((item for item in self._own_roots if item.name == expected), None)
        return Path(os.path.realpath(root)) if root is not None else None

    def _project_read(self, tool_call: dict[str, Any] | None, tool_input: dict[str, Any]) -> bool:
        """Every path of a read or search request is inside one of this session's own roots."""
        raw_paths = request_paths(tool_call, tool_input)
        if not raw_paths or not self._own_roots:
            return False
        roots = [Path(os.path.realpath(root)) for root in self._own_roots]
        for raw in raw_paths:
            resolved = acp_resolve_path(raw, self._cwd)
            if not any(resolved.is_relative_to(root) for root in roots):
                return False
        return True

    def _log_request(
        self, request: PermissionRequest, tool_name: str, tool_input: dict[str, Any]
    ) -> None:
        logs.event(
            "sessions",
            "permission.request",
            session=self._session_id,
            tool=tool_name,
            path=_first_path(tool_input),
        )
        logs.event(
            "sessions",
            "tool.call",
            session=self._session_id,
            level=logs.AI_SUPP,
            tool=tool_name,
            kind=(request.tool_call or {}).get("kind"),
            path=_first_path(tool_input),
        )

    def _request_line(
        self,
        request: PermissionRequest,
        approval_id: str,
        tool_name: str,
        scope: AlwaysScope | None,
    ) -> dict[str, Any]:
        """The log line of the request card."""
        permission: dict[str, Any] = {
            "approval_id": approval_id,
            "toolCall": request.tool_call or _tool_call_fallback(request, approval_id),
            "options": [dict(option) for option in _options(request, scope)],
        }
        if isinstance(request.tool_call, dict):
            permission["view"] = build_view(request.tool_call, previous=None)
        if scope is not None:
            permission["alwaysScope"] = {"kind": scope.kind, "value": scope.value}
        return {
            "source": "acp",
            "ts": now_iso(),
            "type": "permission_request",
            "permission": permission,
        }

    def _decision(
        self,
        request: PermissionRequest,
        decision: str,
        message: str | None,
        scope: AlwaysScope | None,
    ) -> PermissionDecision:
        if decision == "deny":
            return PermissionDecision(behavior="deny", message=message or "Denied by user")
        if decision == "allow_always":
            if scope is not None:
                self._always[scope.key] = self._trusted()
            else:
                decision = "allow"
        _option, option_id = option_for_decision(_options(request, scope), decision)
        return PermissionDecision(
            behavior="allow", updated_input=request.tool_input, option_id=option_id
        )


def _options(request: PermissionRequest, scope: AlwaysScope | None) -> tuple[dict[str, Any], ...]:
    """The options the agent offered (the three chassis ones when it offered none), without
    "always allow" when the request has no scope; with a scope, chassis adds its own when the
    agent offered none, so the card always shows what "always" would cover."""
    options = request.options or DEFAULT_OPTIONS
    if scope is None:
        return tuple(option for option in options if option.get("kind") != "allow_always")
    if any(option.get("kind") == "allow_always" for option in options):
        return options
    return (*options, ALWAYS_OPTION)


def _tool_call_fallback(request: PermissionRequest, approval_id: str) -> dict[str, Any]:
    """A minimal ``ToolCallUpdate`` when an ACP agent sends a permission request without one."""
    call: dict[str, Any] = {
        "toolCallId": request.tool_use_id or approval_id,
        "title": request.tool_name or "Tool",
        "status": "pending",
    }
    if request.tool_name:
        call["name"] = request.tool_name
    if request.tool_input is not None:
        call["rawInput"] = request.tool_input
    return call


def _reference(request: PermissionRequest, tool_name: str, tool_input: dict[str, Any]) -> str:
    """The card's reference: the command, else the path, else the tool name."""
    text = ""
    if request_kind(request.tool_name, request.tool_call) == "execute":
        command = fields.command_of(tool_input)
        if isinstance(command, str):
            text = command
        elif isinstance(command, (list, tuple)):
            text = " ".join(str(piece) for piece in command)
    if not text:
        text = _first_path(tool_input) or tool_name
    return " ".join(text.split())


def _short(text: str) -> str:
    return text[:120]


def _first_path(tool_input: dict[str, Any] | None) -> str | None:
    """The first path-like value of a tool input, for a log line."""
    if not isinstance(tool_input, dict):
        return None
    for key in ("file_path", "path", "notebook_path", "filePath", "target_file"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _elapsed_ms(start: datetime | None) -> int | None:
    if start is None:
        return None
    return int((datetime.now(UTC) - start).total_seconds() * 1000)
