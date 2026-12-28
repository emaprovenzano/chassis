"""Request bodies of the project endpoints."""

from __future__ import annotations

from pydantic import BaseModel


class CheckBody(BaseModel):
    repo: str
    cmd: str


class PathRequest(BaseModel):
    path: str
    allow_broad: bool = False
    new_repo: bool = False
    #: A memory chosen in the import menu, by backup branch: restored into a new ``.chassis/``,
    #: or imported with the Settings rules into one that is already there.
    restore: str | None = None
    #: Replace a memory that already has content (it stays as a ``before-import`` branch).
    confirm: bool = False
    #: A copied folder's own name; with ``copy_confirmed`` it becomes a new project.
    name: str | None = None
    #: The person said yes to adding a copied folder as a new project.
    copy_confirmed: bool = False
    git: dict[str, str] | None = None
    checks: list[CheckBody] | None = None
    #: The person's trust choice for the folder; adding without it is refused.
    trusted: bool | None = None


class DialogRequest(BaseModel):
    #: Ask for a backup file (``.bundle``) instead of a folder.
    file: bool = False


class RelocateRequest(BaseModel):
    path: str


class TrustRequest(BaseModel):
    """The person's trust choice for a registered project."""

    trusted: bool


class MemoryImportRequest(BaseModel):
    #: The backup branch to import: ``project/<id>``.
    branch: str
    #: Replace a memory that already holds content (the current one stays as a branch).
    confirm: bool = False


class TopTodo(BaseModel):
    id: str
    title: str
    priority: int


class ProjectRefusal(BaseModel):
    """A registered project that cannot be opened: the code and its parameters."""

    code: str
    params: dict[str, str] = {}


class ProjectCard(BaseModel):
    """One project of the list. A project that is not available has the first four fields only
    (the route leaves the unset ones out)."""

    id: str
    name: str
    path: str
    available: bool
    running: int | None = None
    open: int | None = None
    needs_you: int | None = None
    last_activity: str | None = None
    top_todo: TopTodo | None = None
    dirty: bool | None = None
    #: The badge colour set in the project's own settings, `#rrggbb`.
    color: str | None = None
    #: The memory or context holds more than its empty templates: no context extraction to offer.
    context_written: bool | None = None
    #: Trusted (True) or Restricted (False); ``None`` for a project that is not available.
    trusted: bool | None = None
    #: Why a registered project cannot be opened (NO_ID, ID_CHANGED, ID_TAKEN, EMBEDDED_GITDIR).
    refusal: ProjectRefusal | None = None
