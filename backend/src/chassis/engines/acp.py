"""ACP engine: run a chassis session on any agent that speaks ACP v1.

The agent is a child process; chassis is the client. Every ``session/update`` frame is logged
unchanged inside the ``ChassisEvent`` envelope (``source: "acp"``), so the UI needs no
translation. All ACP knowledge lives here and in :mod:`chassis.acp`; the session manager still
sees only :class:`~chassis.engines.base.EngineSession` and message dicts.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..acp.jsonrpc import AcpError, AcpProtocolError, JsonRpcClient, StdioAgent
from ..core import logs
from ..core.timeutil import now_iso
from .acp_common import AcpStartError, chassis_version, elapsed_ms
from .acp_permissions import answer_permission
from .acp_servers import _mcp_servers
from .acp_settings import AcpSettings
from .adapters import ensure_adapter
from .auth_errors import login_expired_line
from .base import (
    EngineConfig,
    EngineItem,
    EngineMessage,
    PermissionHandler,
    PromptAttachment,
    SessionCapabilities,
)
from .harnesses import HarnessTable
from .profiles import HarnessProfile, pick_profile

PROTOCOL_VERSION = 1
CLIENT_NAME = "chassis"
#: How long a cancelled turn may take before the whole process group is stopped.
CANCEL_GRACE_S = float(os.environ.get("CHASSIS_ACP_CANCEL_GRACE_S", "10"))
STOP_REASONS = frozenset({"end_turn", "max_tokens", "max_turn_requests", "refusal", "cancelled"})
#: Stop reasons the UI footer treats as a failed turn, as the Claude translator does.
ERROR_STOP_REASONS = frozenset({"max_tokens", "max_turn_requests", "refusal"})
REASONING = "reasoning"
#: Image blocks the agent accepts when it advertises ``promptCapabilities.image`` (D4).
INLINE_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
MAX_INLINE_IMAGE_BYTES = int(3.5 * 1024 * 1024)


class AcpEngine:
    """Start any harness of the table as a chassis engine session."""

    def __init__(self, harnesses: HarnessTable) -> None:
        self._harnesses = harnesses

    async def start(self, config: EngineConfig) -> AcpEngineSession:
        """Spawn the harness and finish the ACP setup, before any prompt is sent."""
        harness = self._harnesses.find(config.harness)
        if harness is None:
            raise AcpStartError(f"unknown harness: {config.harness}")
        profile = pick_profile(harness.profile)
        await ensure_adapter(harness)
        command, args = profile.command(config, harness)
        config = replace(config, env={**config.env, **profile.connection_env(config, harness)})
        session = AcpEngineSession(config, command, args, profile)
        await session.open()
        return session


class AcpEngineSession:
    """One live ACP conversation; what is special to the harness is the profile's."""

    def __init__(
        self,
        config: EngineConfig,
        command: str,
        args: tuple[str, ...],
        profile: HarnessProfile,
    ) -> None:
        self._config = config
        self._command = command
        self._args = args
        self._profile = profile
        self._handler: PermissionHandler | None = None
        self._client: JsonRpcClient | None = None
        self._queue: asyncio.Queue[EngineItem | None] = asyncio.Queue()
        self._session_id: str | None = None
        self._settings = AcpSettings(
            config, profile, request=self._request, warn=self._warn, label=self._label()
        )
        self.capabilities = SessionCapabilities()
        self._suppress_updates = False
        #: Timings of this start: spawn to initialize, then ``session/new``.
        self.spawn_ms: int | None = None
        self.session_new_ms: int | None = None
        self._cancelling = False
        self._prompt: asyncio.Task[None] | None = None
        self._prompted = False
        self._prompt_in_params = False
        #: Whether the chassis tools reached this agent over MCP HTTP.
        self.mcp_http_used = False
        self._cancel_watch: asyncio.Task[None] | None = None
        self._error: BaseException | None = None
        self._closed = False
        self._stopping = False
        #: What each live tool call announced, by ``toolCallId``; a permission request may carry
        #: only its id (Codex), so its missing fields come from here.
        self._tool_calls: dict[str, dict[str, Any]] = {}
        #: The slash commands the agent advertised at session setup.
        self._available_commands: tuple[dict[str, Any], ...] = ()

    # -- EngineSession --------------------------------------------------

    @property
    def session_id(self) -> str | None:
        """The ACP session id, stored like the Claude engine session id."""
        return self._session_id

    @property
    def applied_options(self) -> dict[str, str]:
        """Session config options chassis set (id -> value), e.g. ``{"effort": "high"}``."""
        return dict(self._settings.applied)

    @property
    def mode_at_start(self) -> bool:
        return self._profile.mode_at_start

    @property
    def reviewed(self) -> bool:
        """Whether Automatic runs under the agent's own reviewer right now."""
        return self._settings.reviewed

    @property
    def available_commands(self) -> tuple[dict[str, Any], ...]:
        """The slash commands of the ``session/new``/``resume`` answer, when it carries them."""
        return self._available_commands

    def set_permission_handler(self, handler: PermissionHandler) -> None:
        self._handler = handler

    def __aiter__(self) -> AsyncIterator[EngineItem]:
        return self._iter()

    async def send(self, text: str, attachments: Sequence[PromptAttachment] = ()) -> None:
        if self._prompt is not None and not self._prompt.done():
            raise AcpProtocolError("a turn is already running")
        self._cancelling = False
        self._prompt = asyncio.create_task(self._run_prompt(text, tuple(attachments)))

    async def interrupt(self) -> None:
        self._cancelling = True
        if self._prompt is None or self._prompt.done():
            return
        client = self._client
        if client is not None:
            with contextlib.suppress(Exception):
                await client.notify("session/cancel", {"sessionId": self._session_id})
        self._cancel_watch = asyncio.create_task(self._enforce_cancel())

    async def set_permission_mode(self, mode: str) -> None:
        await self._settings.set_permission_mode(mode)

    async def set_effort(self, effort: str) -> None:
        await self._settings.set_effort(effort)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._prompt is not None and not self._prompt.done() and self._client is not None:
            with contextlib.suppress(Exception):
                await self._client.notify("session/cancel", {"sessionId": self._session_id})
        if self._cancel_watch is not None:
            self._cancel_watch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._cancel_watch
            self._cancel_watch = None
        if self._client is not None:
            await self._client.close()
        if self._prompt is not None and not self._prompt.done():
            self._prompt.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._prompt
        self._profile.cleanup()
        self._queue.put_nowait(None)

    # -- setup ----------------------------------------------------------

    async def open(self) -> None:
        """Spawn the agent and complete initialize + session setup + settings."""
        client = JsonRpcClient(
            StdioAgent(
                command=self._command,
                args=self._args,
                cwd=str(self._config.cwd),
                env=self._environment(),
                secrets=tuple(self._config.secrets),
            ),
            on_notification=self._on_notification,
            on_exit=self._on_exit,
        )
        client.register("session/request_permission", self._on_permission)
        self._client = client
        started = time.monotonic()
        try:
            await client.start()
            await self._initialize()
            self.spawn_ms = elapsed_ms(started)
            opened = time.monotonic()
            await self._open_session()
            self.session_new_ms = elapsed_ms(opened)
            await self._settings.apply(resumed=self._config.resume_session_id is not None)
        except BaseException:
            self._closed = True
            self._profile.cleanup()
            await client.close()
            raise

    def _environment(self) -> dict[str, str]:
        """The process env, the connection's env, then what the harness profile adds."""
        env = {**os.environ, **self._config.env}
        env.update(self._profile.environment(self._config, env))
        return env

    async def _initialize(self) -> None:
        answer = await self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "clientInfo": {"name": CLIENT_NAME, "version": chassis_version()},
                "clientCapabilities": {
                    # The agent uses its own tools: no fs, no terminal, no elicitation.
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                    "session": {"notices": {}},
                    "auth": {"terminal": False},
                    "elicitation": None,
                },
            },
        )
        version = answer.get("protocolVersion")
        if version != PROTOCOL_VERSION:
            raise AcpStartError(
                f"{self._label()} speaks ACP version {version}, chassis needs version "
                f"{PROTOCOL_VERSION}"
            )
        self.capabilities = SessionCapabilities.parse(answer.get("agentCapabilities"))
        self._prompt_in_params = self._profile.prompt_in_params(self._config, self.capabilities)

    async def _open_session(self) -> None:
        http_ok = self.capabilities.mcp_http
        servers = _mcp_servers(self._config.mcp_servers, http_ok=http_ok)
        requested_http = any(
            (server.get("type") or "stdio") == "http"
            for server in (self._config.mcp_servers or {}).values()
            if isinstance(server, dict)
        )
        self.mcp_http_used = http_ok and any(server.get("type") == "http" for server in servers)
        if requested_http and not http_ok:
            await self._warn(
                "chassis tools are not available on this harness",
                f"{self._label()} does not accept MCP servers over HTTP; the memory and todo "
                "tools stay unavailable for this session.",
            )
        params: dict[str, Any] = {
            "cwd": str(self._config.cwd),
            "mcpServers": servers,
            **self._profile.session_params(self._config, self.capabilities),
        }
        resume_id = self._config.resume_session_id
        if resume_id and self._config.fork_session:
            if not self.capabilities.fork:
                raise AcpStartError(f"{self._label()} does not support forking a session")
            answer = await self._request("session/fork", {**params, "sessionId": resume_id})
            session_id = answer.get("sessionId")
            if not isinstance(session_id, str) or not session_id:
                raise AcpStartError(f"{self._label()} returned no session id for the fork")
            self._session_id = session_id
        elif self._config.fork_session:
            raise AcpStartError("a fork needs the session to fork from")
        elif resume_id:
            if self.capabilities.resume:
                answer = await self._request("session/resume", {**params, "sessionId": resume_id})
                self._session_id = resume_id
            elif self.capabilities.load:
                self._suppress_updates = True
                try:
                    answer = await self._request("session/load", {**params, "sessionId": resume_id})
                finally:
                    self._suppress_updates = False
                self._session_id = resume_id
            else:
                raise AcpStartError(
                    f"{self._label()} cannot resume a session: it advertises neither "
                    "session/resume nor session/load"
                )
        else:
            answer = await self._request("session/new", params)
            session_id = answer.get("sessionId")
            if not isinstance(session_id, str) or not session_id:
                raise AcpStartError(f"{self._label()} returned no session id")
            self._session_id = session_id
        self._settings.bind(self._session_id, answer)
        if "availableCommands" in answer:
            commands = answer.get("availableCommands")
            self._available_commands = (
                tuple(dict(row) for row in commands if isinstance(row, dict))
                if isinstance(commands, list)
                else ()
            )
        self.capabilities = replace(
            self.capabilities, modes=SessionCapabilities.parse(None, self._settings.modes).modes
        )

    async def _warn(self, title: str, description: str, **fields: Any) -> None:
        """A notice in the thread; *fields* (``code``, ``path``...) are added to the update."""
        await self._emit(
            {
                "source": "acp",
                "ts": now_iso(),
                "type": "update",
                "update": {
                    "sessionUpdate": "notice",
                    "severity": "warning",
                    "title": title,
                    "description": description,
                    **fields,
                },
            }
        )

    # -- turn -----------------------------------------------------------

    async def _prompt_blocks(
        self, text: str, attachments: Sequence[PromptAttachment] = ()
    ) -> list[dict[str, Any]]:
        """The prompt content: chassis blocks first, once, on a new session (not on a resume).

        ACP has no system-prompt field (``session/new`` takes only ``cwd``,
        ``additionalDirectories``, ``mcpServers`` and ``_meta``), so the instructions travel as
        the first text blocks: the project context (every kind), then the orchestrator prompt.
        After them come the user's text, the list of attached copies and the inline images.
        """
        blocks: list[dict[str, Any]] = []
        if not self._prompted and self._config.resume_session_id is None:
            self._prompted = True
            if self._config.instructions_block:
                # A Restricted session may not read the repo's instruction files; the text
                # goes before the context block, not inside it (its cap would cut the index).
                blocks.append({"type": "text", "text": self._config.instructions_block})
            if self._config.context_block:
                blocks.append({"type": "text", "text": self._config.context_block})
            preamble = self._config.system_prompt_append
            if not self._prompt_in_params and preamble and self._config.kind == REASONING:
                blocks.append(
                    {
                        "type": "text",
                        "text": "<chassis-lead-instructions>\nchassis lead "
                        f"instructions:\n\n{preamble}\n</chassis-lead-instructions>",
                    }
                )
        if text:
            blocks.append({"type": "text", "text": text})
        if attachments:
            lines = ["Attached files (local copies, open them with your tools):"]
            lines.extend(f"- {item.path} ({item.mime}, {item.size} bytes)" for item in attachments)
            blocks.append({"type": "text", "text": "\n".join(lines)})
            if self.capabilities.prompt_image:
                for item in attachments:
                    if item.mime not in INLINE_IMAGE_MIMES or item.size > MAX_INLINE_IMAGE_BYTES:
                        continue
                    data = await asyncio.to_thread(item.path.read_bytes)
                    blocks.append(
                        {
                            "type": "image",
                            "mimeType": item.mime,
                            "data": base64.b64encode(data).decode("ascii"),
                        }
                    )
        return blocks

    async def _run_prompt(self, text: str, attachments: Sequence[PromptAttachment] = ()) -> None:
        try:
            await self._run_turn(text, attachments)
        finally:
            self._tool_calls.clear()

    async def _run_turn(self, text: str, attachments: Sequence[PromptAttachment] = ()) -> None:
        client = self._client
        if client is None:  # pragma: no cover - open() always sets it
            return
        blocks = await self._prompt_blocks(text, attachments)
        # What the agent is actually asked: size and start, to check a channel
        # message arrived without logging a whole conversation.
        logs.event(
            "acp",
            "prompt.sent",
            level=logs.AI_SUPP,
            blocks=len(blocks),
            chars=len(text),
            head=" ".join(text[:80].split()),
        )
        try:
            answer = await client.request(
                "session/prompt",
                {"sessionId": self._session_id, "prompt": blocks},
                timeout=None,
            )
        except AcpError as exc:
            if client.alive:
                # The agent answered with an error (a usage limit, say) and is still there: the
                # turn failed, the session did not.
                reason = str(exc.args[0])
                await self._emit_turn_end(
                    "refusal", login_expired_line(self._config.harness, reason) or reason
                )
                return
            await self._fail_turn(f"the agent failed the prompt: {exc}")
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if self._closed or self._cancelling:
                return
            await self._fail_turn(str(exc) or exc.__class__.__name__)
            return
        stop_reason = answer.get("stopReason")
        if stop_reason not in STOP_REASONS:
            stop_reason = "end_turn"
        await self._emit_turn_end(stop_reason, None)

    async def _emit_turn_end(self, stop_reason: str, text: str | None) -> None:
        await self._emit(
            {
                "source": "acp",
                "ts": now_iso(),
                "type": "turn_end",
                "turn": {
                    "stopReason": stop_reason,
                    "is_error": stop_reason in ERROR_STOP_REASONS,
                    "text": text,
                },
            }
        )

    async def _enforce_cancel(self) -> None:
        prompt = self._prompt
        client = self._client
        if prompt is None or client is None:
            return
        try:
            await asyncio.wait_for(asyncio.shield(prompt), CANCEL_GRACE_S)
        except TimeoutError:
            if self._closed:
                return
            # Our own stop: the EOF on stdout is expected, keep the readable message below.
            self._stopping = True
            await client.terminate()
            await self._fail_turn(
                f"{self._label()} did not answer session/cancel within "
                f"{CANCEL_GRACE_S:.0f}s; chassis stopped it"
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            return

    # -- agent -> client ------------------------------------------------

    async def _on_notification(self, method: str, params: dict[str, Any]) -> None:
        if method != "session/update" or self._suppress_updates:
            return
        update = params.get("update")
        if isinstance(update, dict):
            logs.event(
                "acp",
                "update",
                level=logs.AI_SUPP,
                session=self._session_id,
                type=update.get("sessionUpdate"),
            )
        session_id = params.get("sessionId")
        if session_id is not None and session_id != self._session_id:
            return
        update = params.get("update")
        if not isinstance(update, dict):
            return
        self._settings.observe(update)
        self._observe_tool_call(update)
        await self._emit({"source": "acp", "ts": now_iso(), "type": "update", "update": update})
        for line in self._profile.rate_limits(update):
            await self._emit(line)

    def _observe_tool_call(self, update: dict[str, Any]) -> None:
        """Remember the fields a live tool call announces, so a later permission request that
        carries only its id can be completed with them."""
        kind = update.get("sessionUpdate")
        if kind not in ("tool_call", "tool_call_update"):
            return
        tool_id = update.get("toolCallId")
        if not isinstance(tool_id, str) or not tool_id:
            return
        fields = self._tool_calls.setdefault(tool_id, {})
        for key, value in update.items():
            if key != "sessionUpdate" and value is not None:
                fields[key] = value
        if fields.get("status") in ("completed", "failed"):
            self._tool_calls.pop(tool_id, None)

    def _complete_tool_call(self, tool_call: dict[str, Any] | None) -> dict[str, Any] | None:
        """*tool_call* with the fields it leaves out taken from what the same call announced.

        A field present and not ``null`` in the request always wins: it is what the user is
        approving.
        """
        if tool_call is None:
            return None
        tool_id = tool_call.get("toolCallId")
        announced = self._tool_calls.get(tool_id) if isinstance(tool_id, str) else None
        if not announced:
            return tool_call
        completed = dict(announced)
        for key, value in tool_call.items():
            if value is not None:
                completed[key] = value
        return completed

    async def _on_permission(self, _method: str, params: dict[str, Any]) -> Any:
        raw_call = params.get("toolCall")
        tool_call = self._complete_tool_call(raw_call if isinstance(raw_call, dict) else None)
        if tool_call is not None:
            params = {**params, "toolCall": tool_call}
        return await answer_permission(
            params,
            config=self._config,
            handler=self._handler,
            cancelling=lambda: self._cancelling,
            session_id=self._session_id,
            warn=self._warn,
            own_tool=self._profile.own_tool(tool_call),
        )

    # -- message pump ---------------------------------------------------

    async def _iter(self) -> AsyncIterator[EngineItem]:
        while True:
            item = await self._queue.get()
            if item is None:
                if self._error is not None and not self._closed:
                    raise self._error
                return
            yield item

    async def _emit(self, payload: dict[str, Any]) -> None:
        await self._queue.put(EngineMessage(payload))

    def _on_exit(self, error: AcpProtocolError) -> None:
        if self._closed or self._stopping:
            return
        self._error = error
        self._queue.put_nowait(None)

    async def _fail_turn(self, message: str) -> None:
        if self._closed:
            return
        self._error = AcpProtocolError(message)
        self._queue.put_nowait(None)

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        client = self._client
        if client is None:  # pragma: no cover - open() always sets it
            raise AcpStartError("the agent is not running")
        try:
            return await client.request(method, params)
        except AcpError as exc:
            if exc.code == -32000:
                raise AcpStartError(
                    f"{self._label()} requires a sign-in: run {self._label()}'s own login "
                    "command in a terminal (chassis never handles logins)"
                ) from exc
            raise

    # -- helpers --------------------------------------------------------

    def _label(self) -> str:
        return self._config.harness or Path(self._command).name
