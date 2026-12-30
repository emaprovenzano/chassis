"""Request and response models for the sessions API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from ..runs.schemas import ChassisEvent

PermissionModeName = Literal["default", "acceptEdits", "auto"]
ApprovalDecisionName = Literal["allow", "deny", "allow_always"]


class CreateSessionRequest(BaseModel):
    #: The old request key ``provider`` is still accepted.
    connection: str | None = Field(
        default=None, validation_alias=AliasChoices("connection", "provider")
    )
    #: The session kind (default: worker).
    kind: Literal["reasoning", "worker"] | None = None
    model: str | None = None
    #: Reasoning effort: a Claude level name, or a value the ACP model advertises.
    effort: str | None = None
    permission_mode: PermissionModeName | None = None
    title: str | None = None


class ReopenRequest(BaseModel):
    takeover: bool = False


class HistoryPage(BaseModel):
    """A page of the conversation before the session.

    ``events[].seq`` is negative (``-1`` = last line of the earlier transcript),
    so it never collides with the session's own events (``seq >= 0``).
    """

    events: list[ChassisEvent]
    next_cursor: str | None = None
    total_messages: int


class RenameSessionRequest(BaseModel):
    title: str = Field(min_length=1)


class PurgeRequest(BaseModel):
    """Runs to delete from the trash for good."""

    run_ids: list[str]


class PinRequest(BaseModel):
    pinned: bool


class SendMessageRequest(BaseModel):
    text: str = ""
    attachments: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _needs_text_or_attachments(self) -> SendMessageRequest:
        if not self.text.strip() and not self.attachments:
            raise ValueError("a message needs text or attachments")
        return self


class PermissionModeRequest(BaseModel):
    mode: PermissionModeName


class EffortRequest(BaseModel):
    effort: str = Field(min_length=1, max_length=40)


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecisionName
    message: str | None = None


class ApprovalInfo(BaseModel):
    """A pending permission request shown to the UI."""

    # Every field is always on the wire (null when unset), so the contract lists it as present.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    approval_id: str
    tool_name: str
    input: dict[str, Any] | None = None
    tool_use_id: str | None = None
    created_at: str


class StatusReply(BaseModel):
    status: str


class SessionStatusReply(BaseModel):
    status: str
    session_id: str


class PermissionModeReply(BaseModel):
    mode: PermissionModeName


class EffortReply(BaseModel):
    effort: str


class ApprovalResolved(BaseModel):
    approval_id: str
    decision: ApprovalDecisionName
