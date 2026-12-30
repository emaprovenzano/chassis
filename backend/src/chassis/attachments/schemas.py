"""Request and response models for the attachments API."""

from __future__ import annotations

from pydantic import BaseModel


class AttachmentInfo(BaseModel):
    """What the server knows about one stored attachment: never its content."""

    id: str
    name: str
    size: int
    mime: str
