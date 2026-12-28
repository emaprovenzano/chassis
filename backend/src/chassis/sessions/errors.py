"""Errors of the session layer; the routes map each to an HTTP status."""

from __future__ import annotations


class SessionError(Exception):
    """Base class for session errors mapped to HTTP responses.

    A subclass may set ``code`` (and fill ``params``): the frontend then shows a short, translated
    recap and the technical text only goes to the log.
    """

    code: str = ""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)
        #: Values the frontend's template needs; per instance, never shared by the class.
        self.params: dict[str, str] = {}


class SessionNotFound(SessionError):
    """Unknown session id."""


class SessionClosed(SessionError):
    """The session was already closed."""


class SessionPinned(SessionError):
    """A pinned session must be unpinned before it can be deleted."""


class TurnInProgress(SessionError):
    """A message cannot be sent while another turn is running."""

    code = "turn_in_progress"


class InvalidRequest(SessionError):
    """Bad connection, model or permission mode."""


class ProjectRefusal(SessionError):
    """The project's content would load in an agent and the project is Restricted."""

    def __init__(self, code: str, project: str, **params: str) -> None:
        super().__init__(code)
        self.code = code
        self.params = {"project": project, **params}


class ConnectionUnknown(InvalidRequest):
    """The request names a connection that is not configured."""

    code = "connection_unknown"

    def __init__(self, connection: str, valid: list[str]) -> None:
        super().__init__(
            f"unknown connection: {connection}; use one of these ids: {', '.join(valid) or 'none'}"
        )
        self.params = {"connection": connection}


class ModelNotOffered(InvalidRequest):
    """The agent does not list that model any more."""

    code = "model_not_offered"

    def __init__(self, connection: str, model: str, offered: list[str] | None = None) -> None:
        message = f"model not offered by {connection}: {model}"
        if offered:
            message += f"; use one of these ids: {', '.join(offered)}"
        super().__init__(message)
        self.params = {"connection": connection, "model": model}


class EffortNotOffered(InvalidRequest):
    """The model does not advertise that effort value."""

    code = "effort_not_offered"

    def __init__(self, model: str, effort: str, offered: list[str]) -> None:
        super().__init__(
            f"effort {effort} is not offered by {model}; use one of: {', '.join(offered)}"
        )
        self.params = {"model": model, "effort": effort}


class ApprovalNotFound(SessionError):
    """Unknown or already resolved approval id."""


class EngineStartError(SessionError):
    """The engine failed to start."""


class EngineStartFailed(EngineStartError):
    """The agent did not start: the recap names it, the log has the text."""

    code = "engine_start_failed"

    def __init__(self, message: str, connection: str) -> None:
        super().__init__(message)
        self.params = {"connection": connection}


class FirstTurnFailed(SessionError):
    """The agent answered the first turn of a new session with an error."""

    code = "first_turn_failed"


class ExternalSessionLive(SessionError):
    """The external session still has a running process (HTTP 409)."""

    def __init__(self, pid: int | None, kind: str | None) -> None:
        super().__init__("external_session_live")
        self.pid = pid
        self.kind = kind


class ExternalSessionStillRunning(SessionError):
    """The external process did not exit after SIGTERM (HTTP 409)."""

    def __init__(self, pid: int | None, kind: str | None) -> None:
        super().__init__("external_session_still_running")
        self.pid = pid
        self.kind = kind
