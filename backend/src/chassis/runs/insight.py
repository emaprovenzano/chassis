"""Incremental facts derived from a run log: context usage and subagents."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .schemas import Subagent, SubagentStatus
from .tool_view import tool_view

SUBAGENT_TOOLS = frozenset({"Task", "Agent"})
#: The names a subagent starts with when the agent named it later: an update may give its own.
GENERIC_AGENT_NAMES = frozenset({"subagent", "Agent", "Task", "spawnAgent"})
#: Codex's call that carries every child it knows about and their state.
CODEX_WAIT = "wait"
CODEX_SPAWN = "spawnagent"
OPENCODE_SUBAGENT = "subagent"
DESCRIPTION_MAX_CHARS = 200
#: An agent's own status word, as the subagent card shows it.
STATUS_BY_AGENT_WORD: dict[str, SubagentStatus] = {
    "running": "running",
    "pendinginit": "running",
    "pending": "running",
    "started": "running",
    "inprogress": "running",
    "completed": "done",
    "success": "done",
    "done": "done",
    "failed": "error",
    "error": "error",
    "timeout": "error",
    "cancelled": "stopped",
    "stopped": "stopped",
    "interrupted": "stopped",
}


@dataclass
class LogInsight:
    """State of one log, advanced by reading only the bytes appended since."""

    offset: int = 0
    lines: int = 0
    context_tokens: int | None = None
    context_window: int | None = None
    #: The last ``result`` (external Claude logs) or ``turn_end`` (chassis sessions): a turn ended.
    last_result_seq: int | None = None
    subagents: dict[str, Subagent] = field(default_factory=dict)
    #: The last ``turn_end``: the parent resuming after it is what ends an OpenCode child.
    _turn_end_seq: int | None = None
    #: A child's own id (Codex thread, OpenCode session) -> the call that started it.
    _children: dict[str, str] = field(default_factory=dict)
    #: The calls of a Codex ``spawnAgent``, of its ``wait`` and of an OpenCode ``subagent``.
    _codex: set[str] = field(default_factory=set)
    _waits: set[str] = field(default_factory=set)
    _opencode_ids: set[str] = field(default_factory=set)
    #: OpenCode subagents still running: no end event, closed when the parent resumes.
    _opencode: set[str] = field(default_factory=set)

    def feed(self, seq: int, payload: dict[str, Any]) -> None:
        """Fold one parsed log line (line index *seq*) into the state."""
        if payload.get("type") == "result":
            self.last_result_seq = seq
            window = result_context_window(payload)
            if window is not None:
                self.context_window = window
            return
        if payload.get("type") == "turn_end":
            self._turn_end_seq = seq
            self.last_result_seq = seq
            return
        if payload.get("type") == "update" and isinstance(payload.get("update"), dict):
            self._acp_update(seq, payload)
            return
        if payload.get("parent_tool_use_id"):
            return  # lines produced inside a subagent are not top level
        message = payload.get("message")
        if not isinstance(message, dict):
            return
        kind = payload.get("type")
        when = _text(payload.get("timestamp")) or None
        if kind == "assistant":
            self._assistant(seq, message, when)
        elif kind == "user":
            self._user(message, when)

    def _acp_update(self, seq: int, payload: dict[str, Any]) -> None:
        """One ACP ``session/update``: a tool call of any agent, or the parent moving on."""
        update = payload["update"]
        session_update = update.get("sessionUpdate")
        when = _text(payload.get("ts")) or None
        if session_update == "user_message_chunk":
            # A new user turn, not the background result of a subagent: its children still run.
            self._turn_end_seq = None
            return
        if session_update in ("tool_call", "tool_call_update"):
            self._tool(seq, payload, update, when)
            return
        self._parent_resumed(when)

    def _tool(
        self, seq: int, payload: dict[str, Any], update: dict[str, Any], when: str | None
    ) -> None:
        view = payload.get("tool_view")
        if not isinstance(view, dict):
            view = tool_view(update)
        if view is None:
            return
        tool_id = _text(update.get("toolCallId"))
        if not tool_id:
            return
        known = tool_id in self._codex or tool_id in self._waits or tool_id in self._opencode_ids
        if known or view.get("type") == "subagent":
            # A later line of a call comes without its title: the call id still names it.
            self._subagent(seq, tool_id, update, when)
        if view.get("parent_id") is None:
            # The parent's own work after a turn end: an OpenCode child has reported back.
            self._parent_resumed(when)

    # -- subagents ------------------------------------------------------

    def _subagent(self, seq: int, tool_id: str, update: dict[str, Any], when: str | None) -> None:
        title = _text(update.get("title")).lower()
        raw_input = update.get("rawInput")
        raw_input = raw_input if isinstance(raw_input, dict) else {}
        if title == CODEX_WAIT:
            self._waits.add(tool_id)
        if tool_id in self._waits:
            # The ``completed`` line of the wait is where the children's results arrive.
            self._codex_states(raw_input, when)
            return
        if title == CODEX_SPAWN:
            self._codex.add(tool_id)
        if tool_id in self._codex:
            # Every later line of the call comes without a title (Codex sends it once).
            self._codex_spawn(seq, tool_id, raw_input, when)
            return
        if title == OPENCODE_SUBAGENT:
            self._opencode_ids.add(tool_id)
        if tool_id in self._opencode_ids:
            self._opencode_subagent(seq, tool_id, update, raw_input, when)
            return
        agent = self._ensure(
            seq,
            tool_id,
            when,
            name=_text(raw_input.get("subagent_type")) or _claude_tool_name(update),
            description=_short(_text(raw_input.get("description"))),
        )
        word = _text(update.get("status"))
        if word in ("completed", "failed"):
            agent.status = "done" if word == "completed" else "error"
            agent.ended_at = when

    def _codex_spawn(
        self, seq: int, tool_id: str, raw_input: dict[str, Any], when: str | None
    ) -> None:
        # Codex names no agent: the prompt is what the child was told to do.
        self._ensure(
            seq,
            tool_id,
            when,
            name="subagent",
            description=_short(_text(raw_input.get("prompt"))),
        )
        threads = raw_input.get("receiverThreadIds")
        if isinstance(threads, list):
            for thread in threads:
                if isinstance(thread, str) and thread:
                    self._children[thread] = tool_id
        # ``completed`` here only means "launched": ``agentsStates`` is still ``pendingInit``.
        self._codex_states(raw_input, when)

    def _codex_states(self, raw_input: dict[str, Any], when: str | None) -> None:
        states = raw_input.get("agentsStates")
        if not isinstance(states, dict):
            return
        for child_id, state in states.items():
            tool_id = self._children.get(str(child_id))
            agent = self.subagents.get(tool_id) if tool_id else None
            if agent is None or not isinstance(state, dict):
                continue
            status = subagent_status(_text(state.get("status"))) or "running"
            if status != "running":
                agent.status = status
                agent.ended_at = when

    def _opencode_subagent(
        self,
        seq: int,
        tool_id: str,
        update: dict[str, Any],
        raw_input: dict[str, Any],
        when: str | None,
    ) -> None:
        self._ensure(
            seq,
            tool_id,
            when,
            name=_text(raw_input.get("agent")) or "subagent",
            description=_short(_text(raw_input.get("description"))),
        )
        self._opencode.add(tool_id)
        raw_output = update.get("rawOutput")
        metadata = raw_output.get("metadata") if isinstance(raw_output, dict) else None
        if isinstance(metadata, dict) and _text(metadata.get("sessionID")):
            self._children[_text(metadata.get("sessionID"))] = tool_id

    def _parent_resumed(self, when: str | None) -> None:
        """The parent went on by itself after a turn end: OpenCode's children have reported.

        Limit: OpenCode sends no end event for a background child, and its child
        calls may never complete in the log (seen in a real run). So this closes
        *every* child that was running when the turn ended, at the time of the parent's first
        event after it: in the `S-20261203-205912-06c3` run the `src/test` child is marked done
        about 2 s before it really was. The exact per-child end is an OpenCode child session,
        read through its own server: out of scope, after the release.
        """
        seq = self._turn_end_seq
        if seq is None:
            return
        for tool_id in list(self._opencode):
            agent = self.subagents.get(tool_id)
            if agent is not None and agent.status == "running" and agent.started_seq <= seq:
                agent.status = "done"
                agent.ended_at = when
        self._opencode.clear()
        self._turn_end_seq = None

    def _ensure(
        self,
        seq: int,
        tool_id: str,
        when: str | None,
        *,
        name: str | None,
        description: str | None,
    ) -> Subagent:
        agent = self.subagents.get(tool_id)
        if agent is None:
            agent = Subagent(
                tool_use_id=tool_id,
                name=name or "subagent",
                description=description or "",
                status="running",
                started_seq=seq,
                started_at=when,
            )
            self.subagents[tool_id] = agent
            return agent
        if name and agent.name in GENERIC_AGENT_NAMES:
            agent.name = name
        if description and not agent.description:
            agent.description = description
        return agent

    # -- Claude stream-json (logs written before ACP) -------------------

    def _assistant(self, seq: int, message: dict[str, Any], when: str | None) -> None:
        tokens = context_tokens(message.get("usage"))
        if tokens is not None:
            self.context_tokens = tokens
        content = message.get("content")
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name")
            tool_use_id = block.get("id")
            if name not in SUBAGENT_TOOLS or not isinstance(tool_use_id, str):
                continue
            tool_input = block.get("input")
            tool_input = tool_input if isinstance(tool_input, dict) else {}
            self.subagents[tool_use_id] = Subagent(
                tool_use_id=tool_use_id,
                name=_text(tool_input.get("subagent_type")) or str(name),
                description=_text(tool_input.get("description")),
                status="running",
                started_seq=seq,
                started_at=when,
            )

    def _user(self, message: dict[str, Any], when: str | None) -> None:
        content = message.get("content")
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            subagent = self.subagents.get(str(block.get("tool_use_id")))
            if subagent is not None:
                subagent.status = "error" if block.get("is_error") else "done"
                subagent.ended_at = when


def subagent_status(word: str) -> SubagentStatus | None:
    """The card's status for an agent's own word; ``None`` when the word says nothing."""
    return STATUS_BY_AGENT_WORD.get(word.lower())


def _claude_tool_name(update: dict[str, Any]) -> str | None:
    meta = update.get("_meta")
    if not isinstance(meta, dict):
        return None
    claude = meta.get("claudeCode")
    if isinstance(claude, dict):
        name = claude.get("toolName")
        return name if isinstance(name, str) else None
    return None


def _short(text: str) -> str | None:
    text = " ".join(text.split())
    if not text:
        return None
    return text if len(text) <= DESCRIPTION_MAX_CHARS else text[: DESCRIPTION_MAX_CHARS - 1] + "…"


def context_tokens(usage: Any) -> int | None:
    """Prompt size of one assistant message: input + cache read + cache creation."""
    if not isinstance(usage, dict):
        return None
    total = 0
    for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            total += value
    return total


def result_context_window(payload: dict[str, Any]) -> int | None:
    """Largest ``contextWindow`` in a ``result`` line's per-model usage, if any."""
    usage = payload.get("model_usage")
    if not isinstance(usage, dict):
        usage = payload.get("modelUsage")
    if not isinstance(usage, dict):
        return None
    windows = [
        entry["contextWindow"]
        for entry in usage.values()
        if isinstance(entry, dict)
        and isinstance(entry.get("contextWindow"), int)
        and not isinstance(entry["contextWindow"], bool)
        and entry["contextWindow"] > 0
    ]
    return max(windows) if windows else None


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


class InsightCache:
    """Per-run :class:`LogInsight` objects, advanced lazily and thread-safely."""

    def __init__(self) -> None:
        self._states: dict[str, LogInsight] = {}
        self._lock = threading.Lock()

    def get(self, run_id: str, path: Path) -> LogInsight | None:
        """Return the up-to-date insight for *path*, or ``None`` if unreadable."""
        with self._lock:
            try:
                size = path.stat().st_size
            except OSError:
                self._states.pop(run_id, None)
                return None
            state = self._states.setdefault(run_id, LogInsight())
            if size < state.offset:  # truncated or rotated: start over
                state = self._states[run_id] = LogInsight()
            if size > state.offset:
                self._advance(state, path, size)
            return state

    @staticmethod
    def _advance(state: LogInsight, path: Path, size: int) -> None:
        try:
            with path.open("rb") as handle:
                handle.seek(state.offset)
                data = handle.read(size - state.offset)
        except OSError:
            return
        end = data.rfind(b"\n")
        if end < 0:
            return  # only a partial line so far
        for raw in data[: end + 1].splitlines():
            try:
                payload = json.loads(raw)
            except (ValueError, RecursionError):
                payload = None
            if isinstance(payload, dict):
                state.feed(state.lines, payload)
            state.lines += 1
        state.offset += end + 1
