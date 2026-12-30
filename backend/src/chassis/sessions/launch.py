"""Starting engines for sessions."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .. import instructions, prompts
from ..connections.catalog import ConnectionCatalog
from ..connections.connection import (
    Connection,
    ConnectionRuntime,
    UnknownConnection,
    is_isolated,
)
from ..core import discovery, logs, userdirs
from ..engines.base import (
    Engine,
    EngineConfig,
    EngineSession,
)
from ..engines.harnesses import Harness
from ..engines.profiles import pick_profile
from ..engines.profiles.claude import HARNESS_ID
from ..engines.settingsfile import cleanup_flag_settings
from ..mcp_http import CLI_PATH, McpHttpApp
from ..memory import startblock
from ..memory.usermem import UserMemory
from ..runs.redact import Redactor
from ..runs.registry import RunRegistry
from ..runs.schemas import KINDS
from ..tools.registry import (
    CLI_KIND_ENV,
    CLI_TOKEN_ENV,
    CLI_URL_ENV,
    HTTP_SERVER_NAME,
    STDIO_SERVER_NAME,
    ToolContext,
    memory_context,
)
from ..tools.registry import REASONING as TOOL_REASONING
from ..tools.registry import WORKER as TOOL_WORKER
from ..tools.registry import merge as merge_context
from .constants import CLAUDE_EFFORT_LEVELS, EXTRACTION, REASONING, WORKER
from .errors import (
    EngineStartFailed,
    InvalidRequest,
    ProjectRefusal,
    SessionError,
)

log = logs.get("sessions")


class EngineLauncher:
    """Starts an engine for a session: connection choice, options, tools and the guard roots.

    It owns nothing about live sessions; the manager passes what a session needs and keeps the
    result.
    """

    def __init__(
        self,
        *,
        registry: RunRegistry,
        catalog: ConnectionCatalog,
        cwd: Path,
        engine: Engine | None,
        meta_dir: Path | None,
        mcp: McpHttpApp | None,
        mcp_url: str | None,
        entry_of: Callable[[], Any] | None = None,
        other_projects: Callable[[], tuple[Path, ...]] | None = None,
    ) -> None:
        self.registry = registry
        self.catalog = catalog
        self.cwd = Path(cwd)
        self.engine = engine
        self.meta_dir = Path(meta_dir) if meta_dir is not None else None
        #: The project's registry entry, read at each start: trust changes without a rebuild.
        self.entry_of = entry_of
        #: The roots of the other registered projects, read at each permission request.
        self.other_projects = other_projects
        #: The HTTP MCP endpoint every session reaches the chassis tools on.
        self.mcp = mcp
        self.mcp_url = mcp_url
        #: Channels and gates: attached by ``app.py`` right after construction.
        self.channels: Any = None
        self.project_channels: Any = None
        self.gates: Any = None
        self.settings_dir = registry.runs_dir.parent / "settings"
        # Before any session is restored: a killed server leaves flag settings files (and their
        # tokens) behind, and a restored session writes a new one on its first start.
        cleanup_flag_settings(self.settings_dir)

    def trusted(self) -> bool:
        """Whether this project is Trusted, asked now: no entry (or no registry) is not."""
        entry = self.entry_of() if self.entry_of is not None else None
        return entry is not None and bool(entry.trusted)

    async def open(
        self,
        connection_id: str,
        *,
        model: str,
        permission_mode: str,
        cwd: Path,
        kind: str | None = None,
        effort: str | None = None,
        session_id: str | None = None,
        resume_session_id: str | None = None,
        fork_session: bool = False,
        spec: Path | None = None,
        error: type[SessionError] = InvalidRequest,
        unavailable_hint: str = "",
    ) -> tuple[Connection, ConnectionRuntime, EngineSession]:
        """The start sequence every session shares: connection, availability, runtime, start.

        *error* is what the caller's request answers with (a restored session reports its own
        failures as engine start errors).
        """
        try:
            connection = self.catalog.get(connection_id)
        except UnknownConnection:
            raise error(f"unknown connection: {connection_id}") from None
        info = self.catalog.info(connection)
        if not info.available:
            reason = info.reason or f"connection {connection_id} unavailable"
            raise error(f"{reason}: {unavailable_hint}" if unavailable_hint else reason)
        engine = self.engine
        if engine is None:
            raise error("no engine registered")
        runtime = self.catalog.runtime(connection)
        if permission_mode == "auto" and not self.trusted():
            permission_mode = "default"
        engine_session = await self.start(
            engine,
            runtime,
            connection=connection,
            model=model,
            permission_mode=permission_mode,
            cwd=cwd,
            resume_session_id=resume_session_id,
            fork_session=fork_session,
            kind=kind,
            effort=effort,
            session_id=session_id,
            spec=spec,
        )
        return connection, runtime, engine_session

    def refusal_code(self, connection: Connection, cwd: Path) -> str | None:
        """The refusal code for this connection in this project, when it cannot start here."""
        refusal = self.refusal(connection, cwd)
        return refusal.code if refusal is not None else None

    def refusal(self, connection: Connection, cwd: Path) -> ProjectRefusal | None:
        """Why this connection cannot start in this project, or ``None``."""
        project = Path(cwd).name
        entry = self.entry_of() if self.entry_of is not None else None
        restricted = entry is not None and not bool(entry.trusted)
        if restricted and connection.harness == "codex" and (Path(cwd) / ".codex").exists():
            # Point 0: codex-cli loads a project's `.codex/config.toml` even without trust.
            return ProjectRefusal("CODEX_RESTRICTED", project)
        if restricted and connection.harness == "antigravity":
            # agy loads the repo's MCP servers, hooks, plugins and rules with no way to turn it off
            # (seen with agy 1.5.29).
            return ProjectRefusal("ANTIGRAVITY_RESTRICTED", project)
        harness = self.catalog.harness_table().find(connection.harness)
        if restricted and harness is not None and pick_profile(harness.profile).refuses_repo_config:
            return _generic_refusal(harness, project, (Path(cwd), self.cwd))
        return None

    async def start(
        self,
        engine: Engine,
        runtime: ConnectionRuntime,
        *,
        connection: Connection,
        model: str,
        permission_mode: str,
        cwd: Path,
        resume_session_id: str | None = None,
        fork_session: bool = False,
        kind: str | None = None,
        effort: str | None = None,
        session_id: str | None = None,
        spec: Path | None = None,
    ) -> EngineSession:
        kind = kind or WORKER
        headless = kind == EXTRACTION
        entry = self.entry_of() if self.entry_of is not None else None
        restricted = entry is not None and not bool(entry.trusted)
        refusal = self.refusal(connection, cwd)
        if refusal is not None:
            raise refusal
        instructions_block = self.instructions_block() if restricted and not headless else None
        append = self.prompt("orchestrator") if kind == REASONING else None
        http_server = (
            self.mcp_http_server(session_id, kind, connection.id)
            if session_id is not None and not headless
            else None
        )
        mcp_servers = {HTTP_SERVER_NAME: http_server} if http_server is not None else {}
        env = dict(runtime.env)
        if http_server is not None:
            env.update(cli_env(http_server, kind))
        isolated = is_isolated(connection)
        config = EngineConfig(
            cwd=cwd,
            model=model,
            permission_mode=permission_mode,
            env=env,
            isolate_settings=isolated,
            settings_dir=self.settings_dir,
            api_key_helper=self.catalog.api_key_helper(connection),
            resume_session_id=resume_session_id,
            fork_session=fork_session,
            system_prompt_append=append,
            mcp_servers=mcp_servers,
            # The stdio copy that `chassis init` put in .mcp.json / opencode.json would be a
            # second set of the same tools beside the HTTP one.
            # A headless session has no HTTP server either, and the project's stdio copy would
            # be the only memory tool it could reach.
            disabled_mcp=(STDIO_SERVER_NAME,) if mcp_servers or headless else (),
            # No root at all for a headless session: every write is refused.
            write_roots=() if headless else self.write_roots(kind),
            read_roots=() if headless else self.read_roots(kind, session_id),
            other_projects=self.other_projects,
            own_roots=() if headless else self.session_roots(session_id),
            protected_paths=self.protected_paths(kind),
            user_memory_dir=userdirs.user_memory_dir(),
            harness=connection.harness,
            executable=connection.executable,
            args=connection.args,
            config_dir=connection.config_dir,
            endpoint=connection.endpoint,
            config_options=dict(connection.config_options),
            kind=kind,
            effort=effort,
            secrets=runtime.secrets,
            context_block=None if headless else self.context_block(kind, cwd, spec),
            restricted=restricted,
            instructions_block=instructions_block,
            no_tools=headless,
        )
        logs.event(
            "sessions",
            "session.settings",
            level=logs.AI_SUPP,
            connection=connection.id,
            isolated="yes" if isolated else "no",
            endpoint_host=_host_of(connection.endpoint),
        )
        try:
            return await engine.start(config)
        except Exception as exc:
            message = Redactor(runtime.secrets).text(str(exc) or exc.__class__.__name__)
            logs.event(
                "sessions",
                "engine.start_failed",
                level=logging.ERROR,
                connection=connection.id,
                harness=connection.harness,
                error=message[:2000],
            )
            if http_server is not None and self.mcp is not None and session_id is not None:
                self.mcp.forget(session_id)
            raise EngineStartFailed(message, connection.label) from exc

    def context_block(
        self, kind: str, cwd: Path | None = None, spec: Path | None = None
    ) -> str | None:
        """The project context block of a new session: the memory index (and what is in progress
        for the orchestrator)."""
        if self.meta_dir is None or not self.meta_dir.is_dir():
            return None
        try:
            return startblock.build(
                self.meta_dir, reasoning=kind == REASONING, cwd=cwd, root=self.cwd, spec=spec
            )
        except Exception:  # a missing block must not stop a session
            log.exception("cannot build the project context block")
            return None

    def instructions_block(self) -> str | None:
        """The chassis instructions as their own prompt block (Restricted sessions).

        A Restricted agent may not read the repo's instruction files, so the text the repo's
        ``CLAUDE.md`` block would import is handed over here, once, before the context block.
        """
        if self.meta_dir is None or not self.meta_dir.is_dir():
            return None
        try:
            worktrees = instructions.worktrees_dir(self.cwd, self.meta_dir)
            return instructions.render(self.meta_dir, worktrees)
        except Exception:  # a missing block must not stop a session
            log.exception("cannot render the instructions block")
            return None

    def tool_context(
        self, session_id: str, kind: str, provider: str | None = None
    ) -> ToolContext | None:
        """The tools a session may use, or ``None`` when there is no project memory to serve."""
        if self.meta_dir is None:
            return None
        staging = self.registry.runs_dir.parent / "staging.sqlite"
        try:
            ctx = memory_context(
                self.meta_dir,
                staging,
                self.cwd,
                UserMemory.default(),
                session_id=session_id,
                kind=TOOL_REASONING if kind == REASONING else TOOL_WORKER,
                provider=provider,
            )
        except Exception:  # memory unavailable: no tools rather than a broken session
            log.exception("cannot build the tool context")
            return None
        if kind in (REASONING, WORKER):
            ctx = merge_context(
                ctx,
                channels=self.channels,
                project_channels=self.project_channels,
                gates=self.gates if kind == WORKER else None,
            )
        # Asked at each call, so trusting a project later applies without a new session.
        return merge_context(ctx, trusted=self.trusted)

    def mcp_http_server(
        self, session_id: str, kind: str, provider: str | None = None
    ) -> dict[str, Any] | None:
        """The one MCP entry for the chassis tools (any engine), with a fresh session token."""
        if self.mcp is None or self.mcp_url is None or kind not in (REASONING, WORKER):
            return None
        ctx = self.tool_context(session_id, kind, provider)
        if ctx is None:
            return None
        token = self.mcp.register(ctx)
        logs.event(
            "mcp",
            "server.handoff",
            session=session_id,
            level=logs.AI_SUPP,
            url=self.mcp_url,
            kind=kind,
        )
        return {
            "type": "http",
            "url": self.mcp_url,
            "headers": {"Authorization": f"Bearer {token}"},
        }

    def write_roots(self, kind: str | None) -> tuple[Path, ...] | None:
        """Folders where an orchestrator writes without a card (OpenCode); elsewhere every write
        asks the user. ``None`` leaves workers free.
        """
        if kind != REASONING or self.meta_dir is None:
            return None
        return (self.meta_dir,)

    def read_roots(self, kind: str | None, session_id: str | None = None) -> tuple[Path, ...]:
        """Folders outside the project a session may read without asking.

        The project's worktrees for a reasoning session (it reviews its workers' results there),
        and the session's own attached files, whatever its kind.
        """
        roots: list[Path] = []
        if kind == REASONING and self.meta_dir is not None:
            roots.append(discovery.state_dir_for(meta=self.meta_dir) / "worktrees")
        if session_id:
            roots.append(self.session_files_dir(session_id))
        return tuple(roots)

    def own_roots(self) -> tuple[Path, ...]:
        """This project's own root and worktrees folder: never another project's file."""
        if self.meta_dir is None:
            return (self.cwd,)
        try:
            return (self.cwd, instructions.worktrees_dir(self.cwd, self.meta_dir))
        except Exception:  # noqa: BLE001 - a missing worktrees path must not break the start
            return (self.cwd,)

    def session_roots(self, session_id: str | None = None) -> tuple[Path, ...]:
        """The roots a session reads without a card: root, worktrees folder, meta dir and its
        own attached files folder."""
        roots = list(self.own_roots())
        if self.meta_dir is not None and self.meta_dir not in roots:
            roots.append(self.meta_dir)
        if session_id:
            roots.append(self.session_files_dir(session_id))
        return tuple(roots)

    def session_files_dir(self, session_id: str) -> Path:
        """The session's copies of the files attached to its messages."""
        return self.registry.runs_dir / f"{session_id}.files"

    def protected_paths(self, kind: str | None) -> tuple[Path, ...]:
        """Memory and context files that agents write only through the memory tools."""
        if self.meta_dir is None:
            return ()
        return (self.meta_dir / "memory", self.meta_dir / "context")

    def fill_choice(self, connection: str | None, model: str | None) -> tuple[str, str | None]:
        """An omitted connection or model: there is no default model.

        A missing connection falls to the first enabled model of the first available connection, the
        same order the UI lists them; a missing model to the first model of the chosen connection.
        The UI always sends both, so this is the safety net of the API, of external resume and of
        anything that creates a session without asking.
        """
        if connection is None:
            choice = self.catalog.first_choice()
            if choice is None:
                raise InvalidRequest(
                    "no connection with an enabled model: add one in Settings > Connections"
                )
            profile_id, first_model = choice
            models = self.catalog.models(profile_id)
            keep = model if model is not None and model in models else first_model
            return profile_id, keep
        if model is None:
            models = self.catalog.models(connection)
            return connection, models[0] if models else None
        return connection, model

    def check_effort(self, connection: Connection, effort: str | None) -> str | None:
        """Reject an unknown Claude level; any other harness's value is the model's own."""
        if not effort:
            return None
        if connection.harness == HARNESS_ID and effort not in CLAUDE_EFFORT_LEVELS:
            raise InvalidRequest(
                f"unknown effort level: {effort} (use {', '.join(CLAUDE_EFFORT_LEVELS)})"
            )
        return effort

    def resolve_kind(self, kind: str | None) -> str:
        """The session kind: explicit, else worker."""
        if kind is None:
            return WORKER
        if kind not in KINDS:
            raise InvalidRequest(f"unknown session kind: {kind} (use reasoning or worker)")
        return kind

    def prompt(self, name: str) -> str:
        return _strip_frontmatter(prompts.load(name))

    def resume_target(self, guessed_connection: str, external_model: str) -> tuple[str, str]:
        """Connection guessed from the transcript's model; fall back to the first enabled one."""
        models = self.catalog.models(guessed_connection)
        try:
            connection = self.catalog.get(guessed_connection)
        except UnknownConnection:
            choice = self.catalog.first_choice()
            if choice is None:
                raise InvalidRequest(
                    "no connection with an enabled model: add one in Settings > Connections"
                ) from None
            connection_id, first = choice
            return connection_id, first
        model = external_model if external_model in models else (models[0] if models else "")
        return connection.id, model


def cli_env(http_server: dict[str, Any], kind: str) -> dict[str, str]:
    """The env that lets ``chassis mem`` in the agent's shell reach the session's tools."""
    token = str(http_server["headers"]["Authorization"]).removeprefix("Bearer ")
    return {
        CLI_URL_ENV: str(http_server["url"]).rstrip("/") + CLI_PATH,
        CLI_TOKEN_ENV: token,
        CLI_KIND_ENV: TOOL_REASONING if kind == REASONING else TOOL_WORKER,
    }


def _generic_refusal(
    harness: Harness, project: str, folders: tuple[Path, ...]
) -> ProjectRefusal | None:
    """An agent chassis cannot keep from reading the project's settings starts in a Restricted
    project only when there are none to read; one whose files are not known never does."""
    if not harness.project_config:
        return ProjectRefusal("AGENT_RESTRICTED", project, agent=harness.label)
    for name in harness.project_config:
        if any(os.path.lexists(folder / name) for folder in folders):
            return ProjectRefusal(
                "AGENT_CONFIG_RESTRICTED", project, agent=harness.label, path=name
            )
    return None


def _strip_frontmatter(text: str) -> str:
    """Drop a leading ``---`` YAML block and surrounding blank lines."""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end >= 0:
            newline = text.find("\n", end + 1)
            text = text[newline + 1 :] if newline >= 0 else ""
    return text.strip()


def _host_of(url: str | None) -> str | None:
    """The host of a URL, for a log line: never the path, the query or credentials."""
    if not url:
        return None
    try:
        return urlparse(url).hostname
    except ValueError:
        return None
