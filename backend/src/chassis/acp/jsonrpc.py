"""A small JSON-RPC 2.0 client over a child process' stdio.

The ACP v1 transport is newline-delimited JSON-RPC on the agent's stdin/stdout. Chassis logs
frames **as they are**, so this client keeps plain dicts: there is no SDK schema at runtime and
no field is filtered or renamed. Each agent runs in its own process group so a stop takes its
children with it, and every error and the stderr tail pass through a redactor built from the
connection's secrets.

What the client guarantees:

- one reader task for stdout; a malformed line or a frame over the limit fails the session;
- request ids matched to futures, with a timeout (``None`` for a prompt turn, which can last);
- agent→client requests routed to handlers (permission, fs/terminal refused, elicitation
  declined) and answered on a task of their own, so a slow approval never blocks the reader;
- a bounded, redacted stderr tail for error messages; stderr lines are never logged one by one;
- ``close()`` closes stdin, waits, then terminates and (last resort) kills the whole group.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import logs
from ..core.procs import group_kwargs, resolve_executable, spawn_argv, terminate_tree
from ..runs.redact import Redactor

DEFAULT_FRAME_LIMIT = 8 * 1024 * 1024
REQUEST_TIMEOUT_S = 60.0
TERMINATE_TIMEOUT_S = 3.0
KILL_TIMEOUT_S = 2.0
STDERR_TAIL_LINES = 50
STDERR_TAIL_CHARS = 8192

Handler = Callable[[str, dict[str, Any]], Awaitable[Any]]
NotificationHandler = Callable[[str, dict[str, Any]], Awaitable[None]]
ExitHandler = Callable[["AcpProtocolError"], None]


class AcpError(RuntimeError):
    """A JSON-RPC error answer from the agent."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data

    def __str__(self) -> str:
        return f"agent error {self.code}: {self.args[0]}"


class AcpProtocolError(RuntimeError):
    """The child process broke the protocol or died."""


class JsonRpcMethodError(Exception):
    """Raised by a handler to answer an agent→client request with a JSON-RPC error."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class StdioAgent:
    """How to launch one agent process."""

    command: str
    args: tuple[str, ...]
    cwd: str
    env: Mapping[str, str]
    secrets: tuple[str, ...] = ()


class JsonRpcClient:
    """One agent process and its JSON-RPC connection."""

    def __init__(
        self,
        agent: StdioAgent,
        *,
        frame_limit: int = DEFAULT_FRAME_LIMIT,
        on_notification: NotificationHandler | None = None,
        on_exit: ExitHandler | None = None,
    ) -> None:
        self._agent = agent
        self._frame_limit = frame_limit
        self._on_notification = on_notification
        self._on_exit = on_exit
        self._handlers: dict[str, Handler] = {}
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._next_id = 1
        self._process: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._request_tasks: set[asyncio.Task[None]] = set()
        self._stderr_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
        self._closing = False
        self._failure: AcpProtocolError | None = None
        self._redactor = Redactor(agent.secrets)

    # -- lifecycle ------------------------------------------------------

    @property
    def failure(self) -> AcpProtocolError | None:
        return self._failure

    @property
    def alive(self) -> bool:
        return (
            self._process is not None and self._process.returncode is None and self._failure is None
        )

    def register(self, method: str, handler: Handler) -> None:
        """Answer agent→client requests with *method* through *handler*."""
        self._handlers[method] = handler

    async def start(self) -> None:
        """Spawn the agent and start reading its output."""
        argv = spawn_argv(resolve_executable(self._agent.command), self._agent.args)
        self._process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self._agent.cwd,
            env=dict(self._agent.env),
            **group_kwargs(),
            limit=self._frame_limit,
        )
        logs.event(
            "acp",
            "agent.start",
            command=Path(self._agent.command).name,
            pid=self._process.pid,
        )
        self._stdout_task = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._read_stderr())

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = REQUEST_TIMEOUT_S,
    ) -> dict[str, Any]:
        """Send one request and return its result dict; raise :class:`AcpError` on an error."""
        if self._failure is not None:
            raise self._failure
        request_id = self._next_id
        self._next_id += 1
        logs.event("acp", "rpc.out", method=method, id=request_id)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            await self.notify_request(request_id, method, params)
            if timeout is None:
                response = await future
            else:
                try:
                    response = await asyncio.wait_for(future, timeout)
                except TimeoutError:
                    raise AcpProtocolError(
                        f"{method}: no answer within {timeout:.0f}s{self._tail_suffix()}"
                    ) from None
        finally:
            self._pending.pop(request_id, None)
        error = response.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            message = error.get("message")
            raise AcpError(
                code if isinstance(code, int) else -32603,
                self._redact(message if isinstance(message, str) else "unknown error"),
                error.get("data"),
            )
        result = response.get("result")
        return result if isinstance(result, dict) else {}

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """Send one notification (no answer is expected)."""
        logs.event("acp", "rpc.out", method=method, kind="notification")
        await self._write({"jsonrpc": "2.0", "method": method, "params": params})

    async def notify_request(
        self, request_id: int, method: str, params: dict[str, Any] | None
    ) -> None:
        await self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})

    async def terminate(self, *, grace: float = TERMINATE_TIMEOUT_S) -> None:
        """Stop the process: stdin EOF, then terminate, then kill the whole group."""
        process = self._process
        if process is None:
            return
        if process.returncode is not None:
            # The agent is gone; take anything it left behind in its process group.
            await self._signal()
            return
        with contextlib.suppress(Exception):
            if process.stdin is not None:
                process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), grace)
            await self._signal()
            return
        except TimeoutError:
            pass
        await self._signal()
        try:
            await asyncio.wait_for(process.wait(), KILL_TIMEOUT_S)
            await self._signal()
            return
        except TimeoutError:
            pass
        await self._signal(force=True)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), KILL_TIMEOUT_S)

    async def close(self) -> None:
        """Stop the agent and the reader tasks; never raises."""
        if self._closing:
            return
        self._closing = True
        for task in (self._stdout_task, self._stderr_task):
            if task is not None:
                task.cancel()
        for task in list(self._request_tasks):
            task.cancel()
        await self.terminate()
        tasks = [task for task in (self._stdout_task, self._stderr_task) if task is not None]
        tasks.extend(self._request_tasks)
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._stdout_task = None
        self._stderr_task = None
        self._request_tasks.clear()
        self._fail_pending(AcpProtocolError("connection closed"))

    # -- reading --------------------------------------------------------

    async def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:  # pragma: no cover - start() guarantees it
            return
        stdout = process.stdout
        while True:
            try:
                raw = await stdout.readline()
            except (ValueError, asyncio.LimitOverrunError):
                await self._fail(
                    AcpProtocolError(
                        f"agent sent a frame over the {self._frame_limit} byte limit"
                        f"{self._tail_suffix()}"
                    )
                )
                return
            except asyncio.CancelledError:
                raise
            if not raw:
                logs.event(
                    "acp",
                    "agent.exit",
                    pid=process.pid,
                    code=process.returncode,
                )
                if not self._closing:
                    await self._fail(
                        AcpProtocolError(
                            f"agent closed its output (exit {process.returncode})"
                            f"{self._tail_suffix()}"
                        )
                    )
                return
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except ValueError:
                await self._fail(
                    AcpProtocolError(
                        f"malformed JSON frame: {self._redact(text)[:200]}{self._tail_suffix()}"
                    )
                )
                return
            try:
                await self._dispatch(payload)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # a routing bug must not leave the reader silent
                await self._fail(
                    AcpProtocolError(f"cannot handle a frame: {self._redact(str(exc))}")
                )
                return

    async def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:  # pragma: no cover
            return
        try:
            while raw := await process.stderr.readline():
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line:
                    self._stderr_tail.append(self._redact(line)[:STDERR_TAIL_CHARS])
        except asyncio.CancelledError:
            raise
        except Exception:  # stderr is diagnostic only
            return

    async def _dispatch(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            raise AcpProtocolError("frame is not a JSON object")
        method = payload.get("method")
        if isinstance(method, str):
            logs.event(
                "acp",
                "rpc.in",
                method=method,
                kind="request" if "id" in payload else "notification",
            )
            params = payload.get("params")
            params = params if isinstance(params, dict) else {}
            if "id" in payload:
                task = asyncio.create_task(self._answer(payload["id"], method, params))
                self._request_tasks.add(task)
                task.add_done_callback(self._request_tasks.discard)
            elif self._on_notification is not None:
                await self._on_notification(method, params)
            return
        request_id = payload.get("id")
        future = self._pending.get(request_id) if isinstance(request_id, int) else None
        logs.event("acp", "rpc.in", method="answer", id=request_id)
        if future is not None and not future.done():
            future.set_result(payload)

    async def _answer(self, request_id: Any, method: str, params: dict[str, Any]) -> None:
        handler = self._handlers.get(method, self._fallback)
        try:
            result = await handler(method, params)
        except JsonRpcMethodError as exc:
            await self._reply_error(request_id, exc.code, str(exc))
        except AcpError as exc:
            await self._reply_error(request_id, exc.code, str(exc))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._reply_error(
                request_id, -32603, self._redact(str(exc) or exc.__class__.__name__)
            )
        else:
            await self._reply(request_id, result)

    async def _fallback(self, method: str, _params: dict[str, Any]) -> Any:
        """No fs, no terminal, no elicitation: the agent uses its own tools."""
        if method == "elicitation/create":
            return {"action": "decline"}
        if method.startswith(("fs/", "terminal/")):
            raise JsonRpcMethodError(
                -32601, f"chassis does not provide {method}: use your own tools"
            )
        raise JsonRpcMethodError(-32601, f"method not supported: {method}")

    async def _reply(self, request_id: Any, result: Any) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
        payload["result"] = result if result is not None else {}
        with contextlib.suppress(AcpProtocolError):
            await self._write(payload)

    async def _reply_error(self, request_id: Any, code: int, message: str) -> None:
        with contextlib.suppress(AcpProtocolError):
            await self._write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": code, "message": self._redact(message)},
                }
            )

    # -- writing --------------------------------------------------------

    async def _write(self, payload: dict[str, Any]) -> None:
        process = self._process
        if self._failure is not None:
            raise self._failure
        if process is None or process.stdin is None or process.returncode is not None:
            raise AcpProtocolError(f"agent is not running{self._tail_suffix()}")
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            process.stdin.write(data)
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            raise AcpProtocolError(
                f"agent is not reading its input (exit {process.returncode}){self._tail_suffix()}"
            ) from None

    # -- failures -------------------------------------------------------

    async def _fail(self, error: AcpProtocolError) -> None:
        if self._failure is not None or self._closing:
            return
        self._failure = error
        self._fail_pending(error)
        if self._on_exit is not None:
            self._on_exit(error)

    def _fail_pending(self, error: AcpProtocolError) -> None:
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    async def _signal(self, *, force: bool = False) -> None:
        process = self._process
        if process is None:
            return
        terminate_tree(process.pid, force=force)

    def _redact(self, text: str) -> str:
        return self._redactor.text(text)

    def _tail_suffix(self) -> str:
        lines = [line for line in self._stderr_tail if line.strip()]
        if not lines:
            return ""
        tail = "\n".join(lines[-10:])
        return f"\nstderr tail:\n{tail[:STDERR_TAIL_CHARS]}"
