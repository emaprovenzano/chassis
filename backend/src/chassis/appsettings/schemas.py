"""Request body of the app-settings endpoint."""

from __future__ import annotations

from pydantic import BaseModel

from ..core.contract_version import CONTRACT_VERSION


class MemoryPrefs(BaseModel):
    remote: str | None = None
    push: str | None = None
    #: The one repository for every memory and the folder of the local backup file.
    backup: str | None = None
    backup_dir: str | None = None
    #: ``on`` or ``off``, and the connection and model the extraction runs on.
    extraction: str | None = None
    extraction_connection: str | None = None
    extraction_model: str | None = None


class AppSettingsUpdate(BaseModel):
    language: str | None = None
    user_name: str | None = None
    #: ``light`` or ``dark``: kept in the user memory (the browser holds the theme it shows).
    theme: str | None = None
    #: The editor command the session card runs on the project root.
    editor: str | None = None
    #: The first-run onboarding is over (written at "Ready" or when it is skipped).
    onboarded: bool | None = None
    memory: MemoryPrefs | None = None
    defaults_git: dict[str, str] | None = None


class EditorEntry(BaseModel):
    """One editor installed on this machine, as the picker lists it."""

    command: str
    label: str
    #: A data URL from its .desktop icon; empty when there is none (the UI draws a generic glyph).
    icon: str = ""


class Health(BaseModel):
    status: str
    projects: int
    #: The API contract version this server speaks (``contract/VERSION``).
    contract_version: int = CONTRACT_VERSION


class LoginInfo(BaseModel):
    """One signed-in window or browser, as Settings › Server lists it."""

    #: The first 16 hex chars of the stored hash: the secret never leaves the server.
    id: str
    #: ``app``, ``browser`` or ``cli``; the UI shows app and browser sessions only.
    kind: str
    #: What the User-Agent said: "chassis app", "Firefox · Linux", or empty for an old session.
    label: str
    created: str
    last_seen: str
    #: The session this request came from (false for a header-token request).
    current: bool


class LoginList(BaseModel):
    sessions: list[LoginInfo]


class RevokedCount(BaseModel):
    """How many sessions a "sign out all others" ended."""

    ended: int
