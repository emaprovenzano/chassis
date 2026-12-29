"""Badge colours: the connection colours (app-level ``config.toml``) and this project's colour
(``[appearance]`` in its ``chassis.toml``)."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, field_validator

from .connections.repository import CONNECTION_ID
from .core import safefs, tomlfile
from .core.project import METADATA_FILE
from .sessions.constants import CLOSE_IDLE_S, REASONING, WORKER

#: Keyed by harness id or by connection id: the UI tries the connection first, then its harness.
DEFAULT_CONNECTION_COLORS: dict[str, str] = {"claude-code": "#d49a68", "deepseek": "#6f94f2"}
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
APPEARANCE_HEADER = re.compile(r"^\s*\[\s*appearance(\s*\.[^\]]*)?\]")
ANY_HEADER = re.compile(r"^\s*\[")


class Appearance(BaseModel):
    connection_colors: dict[str, str]
    #: Badge colour of this project (``[appearance] project_color`` in its ``chassis.toml``).
    project_color: str | None = None


class AppearanceUpdate(BaseModel):
    connection_colors: dict[str, str] = {}
    project_color: str | None = None

    @field_validator("project_color")
    @classmethod
    def _valid_project_color(cls, color: str | None) -> str | None:
        if color is not None and not HEX_COLOR.fullmatch(color):
            raise ValueError(f"invalid color: {color!r} (use #rrggbb)")
        return color.lower() if color else color

    @field_validator("connection_colors")
    @classmethod
    def _valid_colors(cls, colors: dict[str, str]) -> dict[str, str]:
        for connection, color in colors.items():
            if not CONNECTION_ID.fullmatch(connection):
                raise ValueError(f"invalid connection id: {connection!r}")
            if not HEX_COLOR.fullmatch(color):
                raise ValueError(f"invalid color for {connection}: {color!r} (use #rrggbb)")
        return {connection: color.lower() for connection, color in colors.items()}


class IdleClose(BaseModel):
    """After how many idle seconds the server closes a session (the UI moves it to Recenti then)."""

    orchestrator: float = CLOSE_IDLE_S[REASONING]
    worker: float = CLOSE_IDLE_S[WORKER]


class AppSettings(BaseModel):
    """What ``/api/settings`` returns: the look of the app and of this project."""

    appearance: Appearance
    idle_close_s: IdleClose = IdleClose()


class AppSettingsUpdate(BaseModel):
    appearance: AppearanceUpdate | None = None


class SettingsStore:
    """Read and write the app-level appearance and this project's badge colour.

    Built per open project because the project colour lives in that project's file; the connection
    colours are shared by the machine (``config.toml``).
    """

    def __init__(self, meta_dir: Path, app_config: Path | None = None) -> None:
        self._meta_dir = Path(meta_dir)
        self._path = self._meta_dir / METADATA_FILE
        self._app_config = Path(app_config) if app_config is not None else None

    def get(self) -> AppSettings:
        return AppSettings(appearance=self._appearance())

    def _appearance(self) -> Appearance:
        """Badge colours are app-level: ``config.toml`` first; without it, a project's file."""
        colors = dict(DEFAULT_CONNECTION_COLORS)
        raw = self._stored_colors()
        if isinstance(raw, dict):
            for connection, color in raw.items():
                if (
                    isinstance(color, str)
                    and CONNECTION_ID.fullmatch(connection)
                    and HEX_COLOR.fullmatch(color)
                ):
                    colors[connection] = color.lower()
        return Appearance(connection_colors=colors, project_color=self._project_color())

    def _project_color(self) -> str | None:
        table = self._read().get("appearance")
        color = table.get("project_color") if isinstance(table, dict) else None
        return color.lower() if isinstance(color, str) and HEX_COLOR.fullmatch(color) else None

    def _stored_colors(self) -> Any:
        if self._app_config is None:
            return _colors_of(self._read())
        app = _colors_of(tomlfile.read(self._app_config))
        if app is not None:
            return app
        return _colors_of(self._read())

    def update(
        self,
        connection_colors: dict[str, str] | None = None,
        project_color: str | None = None,
    ) -> AppSettings:
        """Validate and persist the colours, keeping every other key of the files."""
        colors = (
            {**self._appearance().connection_colors, **connection_colors}
            if connection_colors
            else None
        )
        if colors is not None and self._app_config is not None:
            tomlfile.update(
                self._app_config.parent, self._app_config,
                {"appearance": {"connection_colors": colors}},
            )  # fmt: skip
            colors = None
        self._write(colors, project_color)
        return self.get()

    # -- file access ------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        try:
            data = tomllib.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(
        self,
        colors: dict[str, str] | None,
        project_color: str | None = None,
    ) -> None:
        """Rewrite the ``[appearance.*]`` tables of this project's file, keeping the rest."""
        if colors is None and project_color is None:
            return
        try:
            text = self._path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        kept: list[str] = []
        skipping = False
        for line in text.splitlines():
            if APPEARANCE_HEADER.match(line):
                skipping = True
            elif ANY_HEADER.match(line):
                skipping = False
            if not skipping:
                kept.append(line)
        while kept and not kept[-1].strip():
            kept.pop()
        blocks: list[str] = []
        if project_color is not None:
            blocks.append(f"[appearance]\nproject_color = {_quote(project_color)}")
        if colors is not None:
            lines = "\n".join(
                f"{_quote(connection)} = {_quote(color)}" for connection, color in colors.items()
            )
            blocks.append(f"[appearance.connection_colors]\n{lines}")
        body = "\n".join(kept) + ("\n\n" if kept else "") + "\n\n".join(blocks) + "\n"
        tomllib.loads(body)  # never persist a file we cannot read back
        safefs.write_text(self._meta_dir, self._path, body)


def create_settings_router(
    store: SettingsStore, on_project_write: Callable[[], None] | None = None
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/settings", response_model=AppSettings)
    def get_settings() -> AppSettings:
        return store.get()

    @router.put("/api/settings", response_model=AppSettings)
    def put_settings(body: AppSettingsUpdate) -> AppSettings:
        appearance = body.appearance
        if appearance is None:
            return store.get()
        if not appearance.connection_colors and appearance.project_color is None:
            return store.get()
        saved = store.update(appearance.connection_colors, appearance.project_color)
        if on_project_write is not None and appearance.project_color is not None:
            on_project_write()
        return saved

    return router


def _colors_of(data: dict[str, Any]) -> Any:
    table = data.get("appearance")
    if not isinstance(table, dict):
        return None
    # A file written before connections were called that keeps its colours under the old name.
    return table.get("connection_colors", table.get("provider_colors"))


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
