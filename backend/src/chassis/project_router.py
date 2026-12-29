"""``/api/project``, ``/api/project-settings`` and ``/api/client-log`` of one project."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal, cast

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import instructions
from .core import projectconf, tomlfile, userdirs
from .core.config import Settings
from .core.gitutil import GitFailed
from .core.project import project_info
from .core.reqlog import client_log_router
from .core.userdirs import CONFIG_FILE
from .memory.history import LOCK_FILE
from .memory.repository import MemoryStore, notify_commit

log = logging.getLogger(__name__)


class CheckBody(BaseModel):
    repo: str
    cmd: str


class OpenRequest(BaseModel):
    """What to open: the project root in the file manager, or in the editor."""

    target: Literal["folder", "editor"]


class OpenEditorRequest(BaseModel):
    """One folder of the project, relative to its root: never a command."""

    path: str = "."


class EditorRowBody(BaseModel):
    #: A folder inside the project, written relative (``.`` for the root); never absolute.
    path: str = "."
    #: The editor command; empty = the machine default.
    editor: str = ""


class ProjectSettingsUpdate(BaseModel):
    git: dict[str, str] | None = None
    checks: list[CheckBody] | None = None
    #: ``[channels] loop_limit``; omitted = leave the value alone. It is global: it is written to
    #: ``config.toml``, never to the project.
    loop_limit: int | None = None
    #: The folders this project opens in an editor on this machine. Omitted leaves
    #: them alone; they go to the project registry, never to the project's memory.
    editors: list[EditorRowBody] | None = None


def _normal_path(value: str) -> str:
    """A row's path as stored: relative to the project root, ``"."`` for the root itself."""
    text = value.strip().replace("\\", "/").strip("/")
    return "." if text in ("", ".") else text


def _check_path(value: str) -> str:
    """The normalized path, or a 400: it must stay inside the project."""
    raw = value.strip()
    parts = Path(raw.replace("\\", "/")).parts
    if Path(raw).is_absolute() or ".." in parts:
        raise _invalid_path(raw)
    return _normal_path(raw)


def _invalid_path(path: str) -> HTTPException:
    """A path the project does not hold: the frontend shows the recap from the code."""
    return HTTPException(
        status_code=400,
        detail={"code": "editor_path_invalid", "params": {"path": path}},
    )


def _conf_payload(
    conf: projectconf.ProjectConf,
    loop_limit: int | None = None,
    editors: list[dict[str, str]] | None = None,
    *,
    trusted: bool = False,
    checks_accepted: bool = False,
) -> dict[str, Any]:
    return {
        "git": conf.git,
        "checks": [{"repo": c.repo, "cmd": c.cmd} for c in conf.checks],
        "channels": {
            "loop_limit": loop_limit if loop_limit is not None else projectconf.DEFAULT_LOOP_LIMIT
        },
        # This machine only: the folders and their editors.
        "editors": editors or [],
        # The trust switch, and whether these checks are the accepted ones.
        "trusted": trusted,
        "checks_accepted": checks_accepted,
    }


def _trust_state(entry: Any, conf: projectconf.ProjectConf) -> tuple[bool, bool]:
    """``(trusted, checks_accepted)`` for the settings payload."""
    if entry is None:
        return False, False
    trusted = bool(entry.trusted)
    return trusted, trusted and projectconf.checks_hash(conf.checks) == entry.checks_accepted


def create_project_router(settings: Settings) -> APIRouter:
    """Build the router bound to the settings of one project."""
    router = APIRouter()
    router.include_router(client_log_router)
    config_file = cast(Path, settings.app.config_dir) / CONFIG_FILE
    registry_file = cast(Path, settings.app.config_dir) / "projects.toml"

    def project_root() -> Path:
        """The root, read per request: the contract builder describes the routes with no project."""
        return settings.root.resolve()

    def default_editor() -> str:
        """The machine default: the user memory's editor, else an older config.toml value."""
        from .memory.usermem import UserMemory

        saved = UserMemory.default().default_editor()
        return saved if saved is not None else userdirs.editor_command(tomlfile.read(config_file))

    def registry_entry() -> Any:
        from .projects import service as projects_service

        return projects_service.open_registry(registry_file).find_by_path(settings.root)

    def stored_rows() -> list[dict[str, str]]:
        """The rows saved for this project; the root with the default editor when none is."""
        entry = registry_entry()
        if entry is None or not entry.editors_configured:
            return [{"path": ".", "editor": default_editor()}]
        return [
            {"path": row.path, "editor": row.editor or default_editor()} for row in entry.editors
        ]

    def inside(path: str) -> Path:
        """Resolve a row path under the project root, refusing anything outside it."""
        root = project_root()
        target = (root / path).resolve()
        if target != root and not target.is_relative_to(root):
            raise _invalid_path(path)
        if not target.is_dir():
            raise _invalid_path(path)
        return target

    @router.get("/api/project")
    def project() -> dict[str, Any]:
        payload = project_info(settings)
        entry = registry_entry()
        payload["trusted"] = entry.trusted if entry is not None else None
        return payload

    @router.post("/api/open")
    def open_project_item(body: OpenRequest) -> dict[str, Any]:
        """Open the project root, never a path from the request."""
        from .window import EditorNotFound, OpenFailed, open_in_editor, open_target

        try:
            if body.target == "editor":
                return {
                    "opened": "editor",
                    "command": open_in_editor(settings.root, default_editor()),
                }
            open_target(settings.root)
            return {"opened": "folder"}
        except (EditorNotFound, OpenFailed) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.post("/api/project/open-editor")
    def open_project_editor(body: OpenEditorRequest) -> dict[str, Any]:
        """Open one of the project's rows in its editor.

        Only a folder of a saved row opens, and only with the editor that row holds: the request
        never carries a command.
        """
        from .window import EditorNotFound, OpenFailed, open_in_editor

        path = _check_path(body.path)
        row = next((item for item in stored_rows() if item["path"] == path), None)
        if row is None:
            raise _invalid_path(body.path)
        try:
            return {
                "opened": "editor",
                "command": open_in_editor(inside(path), row["editor"]),
            }
        except (EditorNotFound, OpenFailed) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.get("/api/project-settings")
    def get_project_settings() -> dict[str, Any]:
        limit = userdirs.loop_limit(config_file)
        conf = projectconf.read(settings.meta_dir)
        trusted, accepted = _trust_state(registry_entry(), conf)
        return _conf_payload(conf, limit, stored_rows(), trusted=trusted, checks_accepted=accepted)

    @router.put("/api/project-settings")
    def put_project_settings(body: ProjectSettingsUpdate) -> dict[str, Any]:
        checks = (
            [projectconf.Check(c.repo, c.cmd) for c in body.checks]
            if body.checks is not None
            else None
        )
        limit = userdirs.loop_limit(config_file)
        if "loop_limit" in body.model_fields_set and body.loop_limit is not None:
            try:
                limit = userdirs.set_loop_limit(config_file, body.loop_limit)
            except projectconf.InvalidConf as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from None
        try:
            projectconf.write(settings.root, settings.meta_dir, body.git, checks)
        except projectconf.InvalidConf as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        try:
            if projectconf.commit_conf(settings.meta_dir, "chassis: project settings"):
                notify_commit(
                    MemoryStore(settings.meta_dir, lock_path=settings.state_dir / LOCK_FILE)
                )
        except GitFailed as exc:
            log.warning("%s: chassis.toml not committed: %s", settings.meta_dir, exc)
        if checks is not None:
            # The person typed the checks in Settings: what was saved is what they accepted
            # A restricted project accepts nothing.
            from .projects import service as projects_service

            entry = registry_entry()
            if entry is not None and entry.trusted:
                projects_service.open_registry(registry_file).accept_checks(
                    entry.id, projectconf.checks_hash(checks)
                )
        if body.editors is not None:
            from .projects import service as projects_service
            from .projects.repository import EditorRow

            rows: list[EditorRow] = []
            seen: set[str] = set()
            for item in body.editors:
                path = _check_path(item.path)
                inside(path)
                if path in seen:
                    raise _invalid_path(item.path)
                seen.add(path)
                rows.append(EditorRow(path, item.editor.strip()))
            entry = registry_entry()
            if entry is not None:
                projects_service.open_registry(registry_file).set_editors(entry.id, rows)
        instructions.write(settings.root, settings.meta_dir)
        conf = projectconf.read(settings.meta_dir)
        trusted, accepted = _trust_state(registry_entry(), conf)
        return _conf_payload(conf, limit, stored_rows(), trusted=trusted, checks_accepted=accepted)

    return router
