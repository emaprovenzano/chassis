"""Names and limits shared by the session modules."""

from __future__ import annotations

from collections.abc import Sequence

PERMISSION_MODES = ("default", "acceptEdits", "auto", "plan")
#: How long a server stop waits for the engines to close (``chassis stop`` waits 8 s in all).
SHUTDOWN_TIMEOUT_S = 4.0
#: A live worker session with nothing to do for this long stops its engine and stays restorable.
IDLE_STOP_S = 300.0
TAKEOVER_TIMEOUT_S = 15.0
TAKEOVER_POLL_S = 0.2
MAX_ERROR_CHARS = 2000
#: How long the first message of a new session waits for the agent to show something or fail
#:: an error answer comes at once, a slow first token only holds it this long.
FIRST_TURN_WAIT_S = 15.0
#: Session updates that mean the agent worked on the turn: its answer, its thinking, a tool call.
FIRST_TURN_OUTPUT_UPDATES = frozenset(
    {"agent_message_chunk", "agent_thought_chunk", "tool_call", "tool_call_update", "plan"}
)
#: How much of the agent's last text a session keeps for the missing-report notice (it shows 300).
LAST_TEXT_KEEP = 1000
FINISHED_STATUSES = ("done", "error")
#: Statuses a session has only while a turn is in flight.
INTERRUPTED_STATUSES = ("running", "waiting_approval")
NO_ENGINE_SESSION_ID = "cannot resume: no engine session id"
REASONING = "reasoning"
WORKER = "worker"
#: A session idle for this long is closed by the server: a reasoning session after 12 h,
#: a worker after 30 min. The UI moves it to Recenti at the same time: it reads these from
#: ``/api/settings``, so the two durations live only here.
CLOSE_IDLE_S = {REASONING: 12 * 60 * 60.0, WORKER: 30 * 60.0}
#: The kind of the headless memory-extraction session: no run, no tools, no UI.
EXTRACTION = "extraction"
#: Effort names Claude Code documents for ``CLAUDE_CODE_EFFORT_LEVEL``.
CLAUDE_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max", "default")
#: Effort level names from the lowest up; the extraction runs at the lowest the model offers.
EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

#: Long enough to keep a whole first line: the row cuts it to fit and the tooltip shows it all.
TITLE_MAX = 200


def auto_title(text: str) -> str:
    """First non-empty line of the first message, collapsed and cut to ``TITLE_MAX`` characters."""
    for line in text.splitlines():
        line = " ".join(line.split())
        if line:
            return line if len(line) <= TITLE_MAX else line[: TITLE_MAX - 1].rstrip() + "…"
    return ""


def lowest_effort(levels: Sequence[str]) -> str | None:
    """The lowest of a model's effort levels, or ``None`` when it has none (or only ``default``)."""
    known = [level for level in levels if level in EFFORT_ORDER]
    if known:
        return min(known, key=EFFORT_ORDER.index)
    return next((level for level in levels if level != "default"), None)
