"""Runtime settings: what belongs to the server (``AppSettings``) and to one project
(``ProjectContext``). ``Settings`` pairs one of each, for a single-project app."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from . import userdirs
from .discovery import STATE_DIR_NAME, resolve_meta, state_dir_for
from .gitutil import repo_dirs


def find_meta_dir(root: Path) -> Path:
    """The meta dir of *root*: ``<root>/.chassis``."""
    return resolve_meta(root) or (root / STATE_DIR_NAME).resolve()


@dataclass
class AppSettings:
    """Per-user, per-server configuration: shared by every project."""

    port: int = 0
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    token_hash: str | None = None
    connections_file: Path | None = None
    statusline_file: Path | None = None
    claude_dir: Path | None = None
    config_dir: Path | None = None
    state_dir: Path | None = None

    def __post_init__(self) -> None:
        self.connections_file = Path(
            self.connections_file or userdirs.connections_file()
        ).expanduser()
        statusline = self.statusline_file or userdirs.statusline_file()
        self.statusline_file = Path(statusline).expanduser() if statusline else None
        self.claude_dir = Path(self.claude_dir or userdirs.claude_dir()).expanduser()
        self.config_dir = Path(self.config_dir or userdirs.config_dir()).expanduser()
        self.state_dir = Path(self.state_dir or userdirs.state_dir()).expanduser()


@dataclass
class ProjectContext:
    """One project: where its files, memory and runtime state live."""

    root: Path
    meta_dir: Path | None = None
    state_dir: Path | None = None

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser().resolve()
        if self.meta_dir is None:
            self.meta_dir = find_meta_dir(self.root)
        else:
            self.meta_dir = Path(self.meta_dir).expanduser().resolve()
        if self.state_dir is None:
            self.state_dir = state_dir_for(self.root, self.meta_dir)
        else:
            self.state_dir = Path(self.state_dir).expanduser().resolve()

    @property
    def runs_dir(self) -> Path:
        """Directory holding run meta/log files; created on first access."""
        path = cast(Path, self.state_dir) / "runs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def repos(self) -> list[str]:
        """Git repos of the project relative to the root; ``.`` is the root itself."""
        return [rel for rel, _ in repo_dirs(self.root)]


class Settings:
    """An :class:`AppSettings` and a :class:`ProjectContext` seen as one object."""

    def __init__(
        self,
        root: Path,
        port: int = 0,
        meta_dir: Path | None = None,
        state_dir: Path | None = None,
        connections_file: Path | None = None,
        statusline_file: Path | None = None,
        claude_dir: Path | None = None,
        token: str | None = None,
        token_hash: str | None = None,
    ) -> None:
        self.project = ProjectContext(root, meta_dir, state_dir)
        extra: dict[str, Any] = {"token": token} if token is not None else {}
        self.app = AppSettings(
            port=port,
            token_hash=token_hash,
            connections_file=connections_file,
            statusline_file=statusline_file,
            claude_dir=claude_dir,
            **extra,
        )

    @classmethod
    def of(cls, app: AppSettings, project: ProjectContext) -> Settings:
        """Pair an existing :class:`AppSettings` with a project."""
        settings = cls.__new__(cls)
        settings.app = app
        settings.project = project
        return settings

    # project
    @property
    def root(self) -> Path:
        return self.project.root

    @property
    def meta_dir(self) -> Path:
        assert self.project.meta_dir is not None
        return self.project.meta_dir

    @property
    def state_dir(self) -> Path:
        assert self.project.state_dir is not None
        return self.project.state_dir

    @property
    def runs_dir(self) -> Path:
        return self.project.runs_dir

    # app
    @property
    def port(self) -> int:
        return self.app.port

    @property
    def token(self) -> str:
        return self.app.token

    @property
    def token_hash(self) -> str | None:
        return self.app.token_hash

    @token_hash.setter
    def token_hash(self, value: str | None) -> None:
        self.app.token_hash = value

    @property
    def connections_file(self) -> Path:
        assert self.app.connections_file is not None
        return self.app.connections_file

    @property
    def statusline_file(self) -> Path | None:
        """The opt-in ``[usage] statusline_file`` of ``config.toml``; ``None`` when not set."""
        return self.app.statusline_file

    @property
    def claude_dir(self) -> Path:
        assert self.app.claude_dir is not None
        return self.app.claude_dir
