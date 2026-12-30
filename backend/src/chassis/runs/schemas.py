"""Pydantic models exposed by the run registry API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

EventSource = Literal["claude", "acp"]
EventType = Literal[
    "update",
    "permission_request",
    "permission_resolved",
    "turn_end",
    "init",
    "channel",
]
EffectiveStatus = Literal["running", "waiting_approval", "idle", "done", "error", "lost"]
SubagentStatus = Literal["running", "done", "error", "stopped"]
Tier = Literal["orchestrator", "subshell"]
#: What a session is for: the orchestrator or a worker.
SessionKind = Literal["reasoning", "worker"]
KINDS: tuple[str, ...] = get_args(SessionKind)


class WorktreeRef(BaseModel):
    """One git worktree a worker session runs in."""

    repo: str
    path: str
    branch: str


class QuestionOption(BaseModel):
    """One option of a question the agent asked the user."""

    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)

    label: str
    description: str | None = None


class QuestionItem(BaseModel):
    """One question the agent asked the user."""

    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)

    question: str
    header: str
    options: list[QuestionOption]
    multiple: bool = False


class Question(BaseModel):
    """The question waiting for the user's answer in a session."""

    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)

    id: str
    asked_at: datetime
    questions: list[QuestionItem]


class RunMeta(BaseModel):
    """Contents of ``<run_id>.meta.json``; unknown keys are ignored."""

    # Every field is always on the wire (null when unset), so the contract lists it as present.
    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)

    run_id: str
    task: str
    kind: str
    #: Metas written before connections were named still say ``provider``.
    connection: str = Field(validation_alias=AliasChoices("connection", "provider"))
    #: The harness row of the connection; metas written before it existed have none.
    harness: str | None = None
    model: str
    cwd: str
    status: str
    started_at: datetime
    repo: str | None = None
    branch: str | None = None
    pid: int | None = None
    ended_at: datetime | None = None
    parent: str | None = None
    title: str | None = None
    permission_mode: str | None = None
    #: Session config options chassis applied to an ACP agent, by option id (e.g. effort).
    config_options: dict[str, str] | None = None
    #: The agent's own session id (older metas call it ``sdk_session_id``).
    engine_session_id: str | None = Field(
        default=None, validation_alias=AliasChoices("engine_session_id", "sdk_session_id")
    )
    error: str | None = None
    live: bool | None = None
    #: Set when the server stopped in the middle of a turn: the session was restored, not resumed.
    interrupted: bool | None = None
    stopped: bool | None = None
    role: str | None = None
    #: ``reasoning`` or ``worker``.
    session_kind: SessionKind | None = None
    #: Internal runs (a spec draft) that the sidebar never lists.
    hidden: bool | None = None
    #: A worker sent its final report and waits for the orchestrator to check it.
    done_pending_check: bool | None = None
    #: The title was chosen by the user and never changes by itself.
    title_by_user: bool | None = None
    #: Whether the session's agent got the chassis tools over MCP HTTP.
    chassis_tools: bool | None = None
    worktree: str | None = None
    #: Worker sessions only: one worktree per repo of the spec.
    worktrees: list[WorktreeRef] | None = None
    spec: str | None = None
    external_pid: int | None = None
    external_kind: str | None = None
    resumed_as: str | None = None
    resumed_from: str | None = None
    resumed_from_lines: int | None = None
    pinned: bool | None = None
    #: Moved to Recenti by the user: out of its sidebar section, whatever its age.
    archived: bool | None = None
    #: The agent's own slash commands, as it last advertised them.
    available_commands: list[AgentCommand] | None = None
    #: The question waiting for the user's answer, if any.
    question: Question | None = None

    @field_validator("session_kind", mode="before")
    @classmethod
    def _tolerate_draft_kind(cls, value: Any) -> Any:
        """Spec-draft runs (no longer made) are hidden workers now."""
        return "worker" if value == "draft" else value

    @field_validator("ended_at", mode="before")
    @classmethod
    def _tolerate_bad_ended_at(cls, value: Any) -> Any:
        """Old aborted runs store free text (``"aborted: launcher bug"``)."""
        if isinstance(value, str):
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return None
        return value


def session_kind_of(meta: RunMeta) -> SessionKind | None:
    """The session kind, derived from the old ``role`` for runs written by older versions.

    ``reasoning`` stays reasoning; ``code``/``docs`` were workers; a run with no role is a
    reasoning session only when it continued an external Claude Code one (the rule
    ``runs/registry._tier`` used), else a worker.
    """
    if meta.kind != "session":
        return meta.session_kind
    if meta.session_kind:
        return meta.session_kind
    if meta.role == "reasoning":
        return "reasoning"
    if meta.role in ("code", "docs"):
        return "worker"
    if meta.parent is None and meta.resumed_from and meta.resumed_from.startswith("cc-"):
        return "reasoning"
    return "worker"


class AgentCommand(BaseModel):
    """One slash command an agent advertised over ACP (``available_commands_update``)."""

    name: str
    description: str = ""
    #: The input the command takes, when the agent says (ACP ``input.hint``).
    hint: str | None = None


class Subagent(BaseModel):
    """A top-level ``Task``/``Agent`` tool call and its outcome."""

    tool_use_id: str
    name: str
    description: str
    status: SubagentStatus
    started_seq: int
    #: The log line's own timestamp of the call and of its result: when it started, and when it
    #: ended. A log without timestamps leaves them null.
    started_at: str | None = None
    ended_at: str | None = None


class RunSummary(RunMeta):
    """A run plus the state derived from its process, logs and clock."""

    effective_status: EffectiveStatus
    elapsed_s: float
    now: str | None = None
    cost_usd: float | None = None
    num_turns: int | None = None
    context_tokens: int | None = None
    context_window: int | None = None
    subagents: list[Subagent] | None = None
    tier: Tier = "subshell"
    last_result_seq: int | None = None
    #: When its log last changed: the sidebar moves an idle session to Recenti by this.
    last_active_at: datetime | None = None
    #: External session whose turn ended and waits for the user to answer.
    awaiting_reply: bool = False
    #: The shell command that continues this session in the harness's own CLI, when it has one.
    resume_command: str | None = None
    #: Automatic in this session runs under the agent's own reviewer right now.
    auto_review: bool = False


class ChassisEvent(BaseModel):
    """One event from a run log on the wire.

    The envelope is chassis' (a log line is not an ACP frame); ``update``, ``permission``,
    ``turn`` and ``init`` carry ACP v1 payloads exactly as the protocol defines them, so their
    keys stay camelCase. They are plain dicts on purpose: the translator emits JSON and the tests
    validate it against the pinned ACP schema, instead of duplicating 178 schema definitions.
    """

    # Every field is always on the wire (null when unset), so the contract lists it as present.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    seq: int
    ts: str | None = None
    source: EventSource = "claude"
    parent_tool_call_id: str | None = None
    truncated: bool = False
    type: EventType
    update: dict[str, Any] | None = None
    #: The chassis view of a tool call, whatever agent made it; null for other events.
    tool_view: dict[str, Any] | None = None
    permission: dict[str, Any] | None = None
    turn: dict[str, Any] | None = None
    init: dict[str, Any] | None = None
    #: A channel draft/message/state/gate payload; chassis events, never engine frames.
    channel: dict[str, Any] | None = None
