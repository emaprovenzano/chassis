"""App-level settings of the user (``config.toml``): read them, apply an update."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..commands.launcher import refresh_instructions
from ..core import projectconf, tomlfile, userdirs
from ..core.gitutil import GitFailed
from ..extraction.service import resolved_choice
from ..memory import backup
from ..memory import sync as memory_sync
from ..memory.errors import StoreError
from ..memory.usermem import UserMemory
from ..projects.hub import Hub
from .schemas import AppSettingsUpdate, EditorEntry

THEMES = ("light", "dark")


class InvalidSetting(ValueError):
    """The update carries a value the settings cannot hold."""


class UserMemoryUnavailable(RuntimeError):
    """The user's memory repo could not be created."""


def view(
    config_file: Path, hub: Hub | None = None, user: UserMemory | None = None
) -> dict[str, Any]:
    """The settings; with *hub*, ``extraction.resolved`` is what the extraction really runs on;
    with *user*, ``identity`` is the name, language and theme the user memory holds."""
    data = tomlfile.read(config_file)
    extraction = userdirs.extraction_settings(data)
    extraction["resolved"] = (
        resolved_choice(hub.catalog, extraction["connection"], extraction["model"])
        if hub is not None
        else None
    )
    # The default editor rides with the user memory; an older config.toml value is
    # still read until the person saves it once more.
    saved = user.default_editor() if user is not None else None
    editor = saved if saved is not None else userdirs.editor_command(data)
    return {
        "language": userdirs.configured_language(data),
        "user_name": userdirs.user_name(data),
        "identity": user.identity() if user is not None else None,
        "memory": userdirs.memory_settings(data),
        "editor": {
            "command": editor,
            "resolved": userdirs.editor_path(editor) if editor else None,
        },
        #: The editors installed here: what every editor picker offers.
        "editors": userdirs.detect_editors(),
        "extraction": extraction,
        "defaults_git": userdirs.defaults_git(data),
        "onboarded": userdirs.onboarded(data, len(hub.catalog.list()) if hub is not None else 0),
    }


def editors() -> list[EditorEntry]:
    """The editors installed on this machine, detected now: what the picker lists."""
    return [EditorEntry(**row) for row in userdirs.detect_editors()]


def _patch_of(body: AppSettingsUpdate) -> dict[str, Any]:
    """The ``config.toml`` tables an update sets; ``InvalidSetting`` for a refused value."""
    patch: dict[str, Any] = {}
    if body.language is not None:
        if body.language not in userdirs.UI_LANGUAGES:
            raise InvalidSetting("language must be " + " or ".join(userdirs.UI_LANGUAGES))
        patch.setdefault("user", {})["language"] = body.language
    if body.theme is not None and body.theme not in THEMES:
        raise InvalidSetting("theme must be " + " or ".join(THEMES))
    if body.onboarded is not None:
        patch.setdefault("user", {})["onboarded"] = body.onboarded
    if body.user_name is not None and body.user_name.strip():
        patch.setdefault("user", {})["name"] = body.user_name.strip()
    if body.memory is not None:
        if body.memory.push is not None and body.memory.push not in userdirs.PUSH_MODES:
            raise InvalidSetting("push must be manual, on-stop or auto")
        if body.memory.backup:
            try:
                backup.check_url(body.memory.backup)
            except backup.BackupError as exc:
                raise InvalidSetting(str(exc)) from None
        if body.memory.extraction is not None and body.memory.extraction not in ("on", "off"):
            raise InvalidSetting("extraction must be on or off")
        prefs = {k: v for k, v in body.memory.model_dump().items() if v is not None}
        patch["memory"] = {k: v.strip() for k, v in prefs.items()}
    if body.defaults_git is not None:
        try:
            patch["defaults"] = {"git": projectconf.validate_git(body.defaults_git)}
        except projectconf.InvalidConf as exc:
            raise InvalidSetting(str(exc)) from None
    return patch


def _write(config_file: Path, patch: dict[str, Any]) -> None:
    tomlfile.update(config_file.parent, config_file, patch)
    if "defaults" in patch:  # a table is replaced, not merged
        data = tomlfile.read(config_file)
        data["defaults"] = patch["defaults"]
        tomlfile.write(config_file.parent, config_file, data)


def _sync_user_memory(body: AppSettingsUpdate, config_file: Path, user: UserMemory) -> None:
    remote = body.memory.remote if body.memory is not None else None
    if body.memory is not None:
        try:  # the onboarding's memory step (from scratch) is what creates the user's memory repo
            user.ensure()
        except GitFailed as exc:
            raise UserMemoryUnavailable(str(exc)) from None
    if remote is not None and user.exists():
        memory_sync.set_remote(user.directory, remote.strip())
    saved = body.memory.backup if body.memory is not None else None
    if saved is not None and user.exists():
        memory_sync.set_remote(user.directory, saved.strip(), backup.BACKUP_REMOTE)


def _sync_identity(body: AppSettingsUpdate, user: UserMemory) -> None:
    """Name, language, theme and the default editor go to ``profile.md`` (no memory: no write)."""
    given = {"name": body.user_name, "language": body.language, "theme": body.theme}
    wanted = {key: value.strip() for key, value in given.items() if value and value.strip()}
    if body.editor is not None and not user.exists():
        try:  # the editor lives in the memory, so a machine without one gets it created
            user.ensure()
        except GitFailed as exc:
            raise UserMemoryUnavailable(str(exc)) from None
    if not user.exists():
        return
    try:
        if body.editor is not None:
            user.set_default_editor(body.editor.strip())
        if wanted:
            user.set_identity(wanted)
    except StoreError as exc:
        raise InvalidSetting(f"the user memory refused it: {exc.code}") from None


def update(
    body: AppSettingsUpdate, config_file: Path, user: UserMemory, hub: Hub
) -> dict[str, Any]:
    patch = _patch_of(body)
    if patch:
        _write(config_file, patch)
    _sync_user_memory(body, config_file, user)
    _sync_identity(body, user)
    if body.language is not None:
        for entry in hub.registry.list():
            refresh_instructions(entry)
    return view(config_file, hub, user)
