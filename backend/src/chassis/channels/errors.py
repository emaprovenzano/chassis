"""Channel errors, constants and the small pure helpers the channel modules share."""

from __future__ import annotations

import unicodedata
from typing import Any

from ..sessions.errors import SessionError

#: How long "Send now" waits for the interrupted turn to actually end.
STOP_TIMEOUT_S = 15.0
STOP_POLL_S = 0.1
PRESETS_GONE = (
    'presets are no longer supported: send {"new": {"kind", "connection", "model", "effort"}} '
    "(presets were removed)"
)
TITLE_MAX = 60
FINISHED = ("done", "error")
#: At most this many live workers a project's orchestrators opened over channels.
MAX_LIVE_WORKERS = 4
#: The ``payload`` of a worker's final report: the delivered text asks the orchestrator to verify.
REPORT_PAYLOAD = '{"final_report": true}'


class ChannelError(ValueError):
    """A channel request that cannot be satisfied; the message is safe to show.

    A subclass may set ``code`` (and fill ``params``) like a session error, so the card shows a
    short, translated recap and the technical text only goes to the log.
    """

    code: str = ""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)
        #: Values the frontend's template needs; per instance, never shared by the class.
        self.params: dict[str, str] = {}


class ChannelNotFound(ChannelError):
    """Unknown channel, message or draft."""


class ChannelConflict(ChannelError):
    """A channel/message is in a state that forbids the action."""


class DraftChanged(ChannelConflict):
    """The spec of a waiting draft no longer starts what the card showed."""

    code = "draft_changed"


def from_session_error(exc: SessionError) -> ChannelError:
    """The same refusal as a channel error, code and params kept."""
    error = ChannelError(str(exc))
    error.code = exc.code
    error.params = dict(exc.params)
    return error


def normalise_target(to: Any) -> dict[str, Any]:
    """``to`` from a tool call: a session id, a channel id, or an object."""
    if isinstance(to, dict):
        if "new" in to:
            return {"new": to["new"]}
        if "channel" in to:
            return {"channel": str(to["channel"])}
        if "session" in to:
            return {"session": str(to["session"])}
        raise ChannelError('the target must be a session id, a channel id or {"new": …}')
    if isinstance(to, str):
        value = to.strip()
        if not value:
            raise ChannelError("the target is empty")
        if value.startswith("ch-"):
            return {"channel": value}
        return {"session": value}
    raise ChannelError('the target must be a session id, a channel id or {"new": …}')


def optional_str(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _shown(char: str) -> bool:
    # The joiner stays: emoji are built with it.
    return char.isspace() or char == "\u200d" or unicodedata.category(char) not in ("Cc", "Cf")


def clean_title(text: Any) -> str:
    """A title on one line of whitespace, cut to TITLE_MAX; empty when there is no text."""
    if not isinstance(text, str):
        return ""
    # No control or invisible character: a title names a session, and may not reorder its line.
    line = " ".join("".join(char for char in text if _shown(char)).split())
    if not line:
        return ""
    return line if len(line) <= TITLE_MAX else line[: TITLE_MAX - 1].rstrip() + "…"


def title_of(text: str) -> str:
    for line in text.splitlines():
        cleaned = clean_title(line)
        if cleaned:
            return cleaned
    return "channel"
