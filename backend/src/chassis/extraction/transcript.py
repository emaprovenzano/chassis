"""The part of a session's run log an extraction reads, as plain text.

The log is a list of lines; the cursor of a session is the index of the first line not extracted
yet. The excerpt holds, per turn, the user's message, the tool calls (name and a short result) and
the final answer (what the agent wrote after its last tool call). Long text is cut.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..runs.logline import read_line
from ..runs.redact import redact

USER_MAX = 1500
ANSWER_MAX = 2000
TOOL_TITLE_MAX = 120
TOOL_RESULT_MAX = 200
#: A tool call that writes memory: the MCP tools, or the same commands in the shell.
MEMORY_WRITES = ("mem_write", "mem_str_replace", "mem_append", "chassis mem")
MAX_CHARS = 40_000


@dataclass(frozen=True)
class Excerpt:
    """What one extraction reads; ``end`` is the cursor after it."""

    text: str
    end: int
    turns: int
    tool_calls: int
    #: Turns remain after the excerpt (it hit the size cap).
    more: bool
    #: What the session itself wrote to the memory (arguments of its ``mem_*`` calls, uncut).
    written: tuple[str, ...] = ()


@dataclass
class _Turn:
    user: list[str] = field(default_factory=list)
    tools: list[list[str]] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    answer: str = ""
    closed: bool = False
    end: int = 0

    def started(self) -> bool:
        return bool(self.tools or self.answer)

    def render(self) -> str:
        lines = [f"USER: {_cut(' '.join(self.user), USER_MAX)}"] if self.user else []
        for title, result in self.tools:
            lines.append(f"TOOL: {title}" + (f" -> {result}" if result else ""))
        if self.answer.strip():
            lines.append(f"ASSISTANT: {_cut(self.answer.strip(), ANSWER_MAX)}")
        return "\n".join(lines)


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split()) if "\n" not in text else text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _text_of(content: Any) -> str:
    if isinstance(content, dict):
        text = content.get("text")
        return text if isinstance(text, str) else ""
    return ""


def _result_of(update: dict[str, Any]) -> str:
    parts = [
        _text_of(item.get("content"))
        for item in update.get("content") or []
        if isinstance(item, dict) and item.get("type") == "content"
    ]
    return _cut(" ".join(p for p in parts if p), TOOL_RESULT_MAX)


def read(
    log_path: Path, session_id: str, start: int, *, final: bool, max_chars: int = MAX_CHARS
) -> Excerpt:
    """The excerpt of the lines from *start* on.

    A turn still running is left for next time unless *final* (the session is over). The excerpt
    stops before the turn that would pass *max_chars*, so nothing is lost: the cursor is just
    before it and ``more`` is set.
    """
    try:
        lines = log_path.read_bytes().splitlines()
    except OSError:
        return Excerpt("", start, 0, 0, False)
    turns = _turns(lines, session_id, start)
    complete = [t for t in turns if t.closed or final]
    shown: list[str] = []
    written: list[str] = []
    size = 0
    end = start
    tool_calls = 0
    for turn in complete:
        text = turn.render()
        if not text:
            end = turn.end
            continue
        if shown and size + len(text) > max_chars:
            return Excerpt("\n\n".join(shown), end, len(shown), tool_calls, True, tuple(written))
        shown.append(redact(text[:max_chars]))
        written += turn.written
        size += len(text)
        tool_calls += len(turn.tools)
        end = turn.end
    return Excerpt("\n\n".join(shown), end, len(shown), tool_calls, False, tuple(written))


def _turns(lines: list[bytes], session_id: str, start: int) -> list[_Turn]:
    turns: list[_Turn] = []
    current = _Turn()
    by_call: dict[str, list[str]] = {}
    for seq in range(start, len(lines)):
        for event in read_line(seq, lines[seq]):
            current.end = seq + 1
            if event.type == "turn_end":
                current.closed = True
                turns.append(current)
                current = _Turn(end=seq + 1)
                by_call = {}
            elif event.type == "update" and event.update:
                _update(current, by_call, event.update)
            elif event.type == "channel" and event.channel:
                _channel(current, event.channel, session_id)
        if not current.started() and not current.user:
            current.end = seq + 1
    if current.user or current.started():
        turns.append(current)
    return turns


def _update(turn: _Turn, by_call: dict[str, list[str]], update: dict[str, Any]) -> None:
    kind = update.get("sessionUpdate")
    if kind == "user_message_chunk":
        if turn.started():  # the agent already answered: this is the next message
            turn.user = []
        turn.user.append(_text_of(update.get("content")))
    elif kind == "agent_message_chunk":
        turn.answer += _text_of(update.get("content"))
    elif kind == "tool_call":
        title = _cut(str(update.get("title") or update.get("name") or "tool"), TOOL_TITLE_MAX)
        entry = [title, ""]
        turn.tools.append(entry)
        turn.answer = ""
        raw = update.get("rawInput")
        values = [v for v in raw.values() if isinstance(v, str)] if isinstance(raw, dict) else []
        if any(m in " ".join([title, *values]) for m in MEMORY_WRITES):
            turn.written += values
        call_id = update.get("toolCallId")
        if isinstance(call_id, str):
            by_call[call_id] = entry
    elif kind == "tool_call_update":
        call = by_call.get(str(update.get("toolCallId")))
        if call is not None and update.get("status") in ("completed", "failed"):
            call[1] = _result_of(update)


def _channel(turn: _Turn, channel: dict[str, Any], session_id: str) -> None:
    """A message between sessions: the task a worker got, or what it sent back."""
    if channel.get("kind") != "message":
        return
    text = _cut(str(channel.get("text") or ""), USER_MAX)
    if not text:
        return
    if channel.get("to") == session_id:
        who = str(channel.get("from_title") or channel.get("from") or "a session")
        turn.user.append(f"[message from {who}] {text}")
    elif channel.get("from") == session_id:
        turn.tools.append([f"message sent to {channel.get('to_title') or channel.get('to')}", text])
