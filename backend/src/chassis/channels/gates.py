"""Checkpoint gates: run the project's checks in a worker's worktrees, with no LLM.

A worker calls the ``checkpoint`` tool with its spec; chassis runs the ``[[checks]]`` of the
project (Settings › Checks) for the repos of that spec, sequentially, in the worktree of each repo
on the spec's branch (the agent creates them, chassis finds them with ``git
worktree``). The result is a card in the worker's thread and a message to its reasoning session
when a channel exists.

Limits are constants, not settings: 600 s per command (the e2e suite alone takes a few minutes), at
most 1 MiB captured per command, the last 64 KiB shown. On timeout the whole process group gets
SIGTERM, then SIGKILL after 5 s: ``uv run pytest`` spawns children that must die with it.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .. import instructions
from ..core import logs, projectconf
from ..core.discovery import DiscoveryError
from ..core.gitutil import run_git
from ..core.procs import group_kwargs, terminate_tree
from ..memory import specs
from .errors import ChannelError
from .repository import now

GATE_TIMEOUT_S = 600.0
KILL_GRACE_S = 5.0
TAIL_BYTES = 64 * 1024
SUMMARY_MAX = 300
MAX_SUMMARY_SPEC = 500
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class GateError(ValueError):
    """A checkpoint that cannot run; the message is safe to show."""


def spec_path(meta_dir: Path, spec: str) -> Path:
    """``S-00040``, ``S-00040.md`` or a path inside the meta's ``specs/``; nothing outside it."""
    specs_dir = (Path(meta_dir) / "specs").resolve()
    name = spec.strip()
    candidate = Path(name)
    if not candidate.is_absolute():
        candidate = specs_dir / (name if name.endswith(".md") else f"{name}.md")
        if not candidate.is_file():
            candidate = Path(meta_dir) / name
    candidate = candidate.resolve()
    if not candidate.is_relative_to(specs_dir) or not candidate.is_file():
        raise GateError(f"spec not found in specs/: {name}")
    return candidate


def repo_dir(root: Path, repo: str) -> Path:
    """The checkout folder of *repo* under *root*: the root itself for "." or its own name."""
    base = Path(root)
    name = str(repo).strip()
    if name in ("", ".") or name == base.name:
        return base
    return base / repo


def worktree_on(repo: Path, branch: str) -> Path | None:
    """The checkout of *repo* (main folder or a worktree) that is on *branch*, if any."""
    listed = run_git(repo, "worktree", "list", "--porcelain")
    if listed is None:
        return None
    path: Path | None = None
    for line in listed.splitlines():
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}" and path is not None:
            return path
    return None


def _own_checkout(root: Path, meta: Path, checkout: Path) -> bool:
    """Whether *checkout* is inside the project or its worktrees folder."""
    found = checkout.resolve()
    if found.is_relative_to(Path(root).resolve()):
        return True
    try:
        worktrees = instructions.worktrees_dir(Path(root), Path(meta))
    except DiscoveryError:  # no usable id: the project has no worktrees folder
        return False
    return found.is_relative_to(worktrees.resolve())


def spec_workplace(meta_dir: Path, root: Path, spec: str) -> tuple[specs.SpecInfo, Path]:
    """Where a worker of *spec* starts: its repo's worktree, or the common parent of several."""
    meta = Path(meta_dir)
    project_root = Path(root)
    try:
        info = specs.parse_spec(spec_path(meta, spec))
    except (GateError, specs.SpecError) as exc:
        raise ChannelError(str(exc)) from None
    resolved_root = project_root.resolve()
    checkouts: list[Path] = []
    for repo in info.repos:
        folder = repo_dir(project_root, repo).resolve()
        if not folder.is_relative_to(resolved_root):
            raise ChannelError(
                f"{repo} of {info.path.stem} is outside this project: "
                "a spec may only name the project's own repos"
            )
        found = worktree_on(folder, info.branch)
        if found is None or found.resolve() == resolved_root:
            raise ChannelError(
                f"create the worktree of {info.path.stem} before delegating: "
                f"no checkout of {repo} on {info.branch}"
            )
        if not _own_checkout(project_root, meta, found):
            raise ChannelError(
                f"{repo} of {info.path.stem} is outside this project: "
                "a spec may only name the project's own repos"
            )
        checkouts.append(found)
    if len(checkouts) == 1:
        return info, checkouts[0]
    common = Path(os.path.commonpath([str(path.resolve()) for path in checkouts]))
    worktrees_dir = instructions.worktrees_dir(project_root, meta).resolve()
    if common.parent != worktrees_dir:
        raise ChannelError(
            f"create the worktrees of {info.path.stem} in one folder directly under {worktrees_dir}"
        )
    return info, common


class GateService:
    """Runs the checks of one project for a worker session."""

    def __init__(
        self,
        *,
        manager: Any,
        meta_dir: Path,
        runs_dir: Path,
        channels: Any = None,
        root: Path | None = None,
        timeout_s: float = GATE_TIMEOUT_S,
        entry_of: Callable[[], Any] | None = None,
    ) -> None:
        self._manager = manager
        self._meta_dir = Path(meta_dir)
        self._root = Path(root) if root is not None else Path(manager.root)
        self._gates_dir = Path(runs_dir) / "gates"
        self._channels = channels
        self._timeout_s = timeout_s
        #: The project's registry entry, read at each run: trust and accepted checks change
        #: without the app being rebuilt.
        self._entry_of = entry_of

    def attach_channels(self, channels: Any) -> None:
        self._channels = channels

    async def run(
        self, session_id: str, number: int, summary: str, spec: str = ""
    ) -> dict[str, Any]:
        """Run one checkpoint; returns the gate payload (also appended to the worker thread)."""
        session = self._manager.maybe_get(session_id)
        if session is None:
            raise GateError("this session is not open")
        if session.kind != "worker":
            raise GateError("only a worker session runs a checkpoint")
        note = (summary or "").strip()[:MAX_SUMMARY_SPEC]
        # Read once: the list the person accepted is the list that runs.
        configured = projectconf.read(self._meta_dir).checks
        refused = self._refusal(note, number, configured)
        if refused is not None:
            await self._publish(session, refused)
            return refused
        chosen = spec_path(self._meta_dir, spec) if spec.strip() else session.spec
        if not chosen:
            raise GateError("name your spec (e.g. S-00040): the checks cannot be chosen without it")
        try:
            info = specs.parse_spec(Path(chosen))
        except specs.SpecError as exc:
            raise GateError(str(exc)) from None
        checks = [
            check
            for check in configured
            if self._repo_key(check.repo) in {self._repo_key(repo) for repo in info.repos}
        ]
        if not checks:
            gate = {
                "ok": True,
                "skipped": "no checks configured for these repos",
                "number": number,
                "summary": note,
                "commands": [],
                "duration_ms": 0,
                "created_at": now(),
            }
            await self._publish(session, gate)
            return gate

        worktrees = {self._repo_key(item.repo): Path(item.path) for item in session.worktrees or []}
        for repo in info.repos:
            found = worktree_on(repo_dir(self._root, repo), info.branch)
            if found is not None and _own_checkout(self._root, self._meta_dir, found):
                worktrees.setdefault(self._repo_key(repo), found)
        commands: list[dict[str, Any]] = []
        started = time.monotonic()
        for check in checks:
            repo_name = self._repo_key(check.repo)
            worktree = worktrees.get(repo_name)
            if worktree is None:
                commands.append(
                    {
                        "repo": repo_name,
                        "cmd": check.cmd,
                        "exit_code": None,
                        "summary_line": "skipped: no worktree for this repo",
                        "duration_ms": 0,
                        "timed_out": False,
                        "skipped": True,
                    }
                )
                continue
            result = await self._run_command(check.cmd, worktree)
            self._write_output(session_id, number, repo_name, result["output"])
            commands.append(
                {
                    "repo": repo_name,
                    "cmd": check.cmd,
                    "exit_code": result["exit_code"],
                    "summary_line": _summary_line(result["output"], result["timed_out"]),
                    "duration_ms": result["duration_ms"],
                    "timed_out": result["timed_out"],
                    "skipped": False,
                    "truncated": result["truncated"],
                    "output_url": f"/api/gates/{quote(session_id)}/{number}/{quote(repo_name)}",
                }
            )
        ok = all(command["skipped"] or command["exit_code"] == 0 for command in commands)
        gate = {
            "ok": ok,
            "number": number,
            "summary": note,
            "commands": commands,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "created_at": now(),
        }
        logs.event(
            "gates",
            "gate.end",
            session=session_id,
            number=number,
            ok="yes" if ok else "no",
            duration_ms=gate["duration_ms"],
            commands=len(commands),
        )
        await self._publish(session, gate)
        return gate

    def _refusal(
        self, note: str, number: int, configured: list[projectconf.Check]
    ) -> dict[str, Any] | None:
        """The gate a Restricted project or unaccepted checks get, before any command runs."""
        entry = self._entry_of() if self._entry_of is not None else None
        if entry is None:
            return None  # no registry here (a single-project app): as before
        if not entry.trusted:
            return {
                "ok": False,
                "refused": "restricted",
                "message": "this project is in restricted mode: its checks do not run",
                "number": number,
                "summary": note,
                "commands": [],
                "duration_ms": 0,
                "created_at": now(),
            }
        current = projectconf.checks_hash(configured)
        if current != entry.checks_accepted:
            return {
                "ok": False,
                "refused": "not_accepted",
                "message": (
                    "the project's checks changed since they were accepted: "
                    "the person must accept them in chassis"
                ),
                "number": number,
                "summary": note,
                "commands": [],
                "duration_ms": 0,
                "created_at": now(),
            }
        return None

    async def _publish(self, session: Any, gate: dict[str, Any]) -> None:
        # The card in the worker's own thread (all engines: the line is a chassis event envelope).
        session.append_event(
            {
                "source": "acp",
                "ts": now(),
                "type": "channel",
                "channel": {
                    "kind": "gate",
                    "channel_id": None,
                    "message_id": None,
                    "gate": gate,
                    "status": "delivered",
                },
            }
        )
        if self._channels is not None:
            await self._channels.deliver_gate(session.id, gate)

    async def _run_command(self, cmd: str, cwd: Path) -> dict[str, Any]:
        import asyncio

        return await asyncio.to_thread(self._run_command_sync, cmd, cwd)

    def _run_command_sync(self, cmd: str, cwd: Path) -> dict[str, Any]:
        started = time.monotonic()
        logs.event("gates", "command.start", command=cmd, repo=cwd.name)
        try:
            process = subprocess.Popen(
                cmd,
                shell=True,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **group_kwargs(),
            )
        except OSError as exc:
            return {
                "exit_code": None,
                "timed_out": False,
                "output": f"cannot start the command: {exc}",
                "truncated": False,
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        captured = bytearray()
        state = {"total": 0}

        def drain() -> None:
            stream = process.stdout
            if stream is None:  # pragma: no cover - PIPE was requested
                return
            while True:
                chunk = stream.read(8192)
                if not chunk:
                    return
                state["total"] += len(chunk)
                # Keep the tail only: a failing test prints its verdict at the end.
                if len(chunk) >= TAIL_BYTES:
                    captured[:] = chunk[-TAIL_BYTES:]
                else:
                    captured.extend(chunk)
                    if len(captured) > TAIL_BYTES:
                        del captured[: len(captured) - TAIL_BYTES]

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        timed_out = False
        try:
            process.wait(timeout=self._timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_group(process)
        exit_code = None if timed_out else process.returncode
        reader.join(timeout=10)
        if reader.is_alive() and process.stdout is not None:
            with contextlib.suppress(Exception):
                process.stdout.close()
        truncated = state["total"] > TAIL_BYTES
        data = bytes(captured)
        text = data.decode("utf-8", errors="replace")
        if truncated:
            text = f"… output truncated ({state['total']} bytes) …\n{text}"
        duration_ms = int((time.monotonic() - started) * 1000)
        logs.event(
            "gates",
            "command.end",
            command=cmd,
            repo=cwd.name,
            exit_code=exit_code,
            timed_out="yes" if timed_out else "no",
            duration_ms=duration_ms,
        )
        return {
            "exit_code": exit_code,
            "timed_out": timed_out,
            "output": text,
            "truncated": truncated,
            "duration_ms": duration_ms,
        }

    def _write_output(self, session_id: str, number: int, repo: str, text: str) -> Path:
        directory = self._gates_dir / session_id / f"gate-{number}"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{_safe(repo)}.log"
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def _repo_key(self, repo: str) -> str:
        """A repo key: its directory name; ``.`` (the project root) uses the root's name."""
        value = str(repo).strip()
        if value in ("", "."):
            return self._root.name
        return Path(value).name

    def output(self, session_id: str, number: int, repo: str) -> str | None:
        """The stored output of one command, when it exists."""
        if not re.fullmatch(r"T?-?[A-Za-z0-9._-]+", session_id):
            return None
        if not (1 <= int(number) <= 999):
            return None
        path = self._gates_dir / session_id / f"gate-{int(number)}" / f"{_safe(repo)}.log"
        try:
            resolved = path.resolve()
            resolved.relative_to(self._gates_dir.resolve())
        except (OSError, ValueError):
            return None
        try:
            return resolved.read_text(encoding="utf-8")
        except OSError:
            return None


def _terminate_group(process: subprocess.Popen[bytes]) -> None:
    """Terminate the process group; after a grace period, kill it."""
    terminate_tree(process.pid)
    try:
        process.wait(timeout=KILL_GRACE_S)
        return
    except subprocess.TimeoutExpired:
        pass
    terminate_tree(process.pid, force=True)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=KILL_GRACE_S)


def _summary_line(output: str, timed_out: bool) -> str:
    if timed_out:
        return f"timed out after {int(GATE_TIMEOUT_S)}s"
    for line in reversed(output.splitlines()):
        clean = ANSI_RE.sub("", line).strip()
        if clean:
            return clean[:SUMMARY_MAX]
    return "(no output)"


def _safe(name: str) -> str:
    cleaned = SAFE_NAME.sub("_", name.replace("/", "_").replace("\\", "_")).strip("._-")
    return cleaned or "repo"


__all__ = [
    "GATE_TIMEOUT_S",
    "GateError",
    "GateService",
    "repo_dir",
    "spec_path",
    "spec_workplace",
    "worktree_on",
]
