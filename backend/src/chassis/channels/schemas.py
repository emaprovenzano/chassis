"""Response models of the channels API: what the service returns today, field for field."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ChannelMember(BaseModel):
    id: str
    title: str
    kind: str
    project: str | None = None
    project_name: str | None = None


class ChannelInfo(BaseModel):
    id: str
    status: Literal["open", "paused", "closed"]
    members: list[ChannelMember]
    #: Messages still waiting for delivery.
    pending: int
    auto_messages: int
    loop_limit: int
    opened_by: str
    created_at: str
    updated_at: str
    last_message_at: str | None


class SessionTarget(BaseModel):
    """An open session a message can be sent to."""

    id: str
    title: str
    kind: str
    connection: str
    model: str
    busy: bool
    status: str


class DraftInfo(BaseModel):
    """A first message waiting for the user's Invia."""

    model_config = ConfigDict(populate_by_name=True)

    draft_id: str | None
    message_id: int
    from_: str = Field(alias="from")
    from_title: str
    target: dict[str, Any]
    text: str
    status: str
    created_at: str


class ChannelMessage(BaseModel):
    """One message of a channel, read-only."""

    model_config = ConfigDict(populate_by_name=True)

    id: int
    kind: Literal["message", "gate", "system"]
    from_: str = Field(alias="from")
    from_title: str
    text: str
    status: str
    created_at: str
    delivered_at: str | None


class DraftConfirmed(BaseModel):
    draft_id: str | None
    channel: str
    message: int
    status: str
    to: str


class MessageState(BaseModel):
    """The id and state of a channel message after an action on it."""

    id: int
    status: str
