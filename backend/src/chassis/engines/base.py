"""Engine adapter protocol: chassis sessions talk to harnesses through this."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

#: The agent's own "default" model or effort entry: never offered, the picker shows what is used.
#: It lives here because both the harness profiles and the connections read it.
HARNESS_DEFAULT = "default"


@dataclass(frozen=True)
class EngineConfig:
    """Everything an engine needs to open one interactive session."""

    cwd: Path
    model: str
    permission_mode: str
    env: dict[str, str] = field(default_factory=dict)
    resume_session_id: str | None = None
    fork_session: bool = False
    include_partial_messages: bool = True
    system_prompt_append: str | None = None
    mcp_servers: dict[str, Any] = field(default_factory=dict)
    #: Servers the project's own config (.mcp.json, opencode.json) would load that this session
    #: must not see: the stdio copy of tools already handed over in ``mcp_servers``.
    disabled_mcp: tuple[str, ...] = ()
    #: Where the main agent edits without a card (OpenCode); elsewhere each write asks the user.
    write_roots: tuple[Path, ...] | None = None
    #: Folders outside the project the main agent may read without asking.
    read_roots: tuple[Path, ...] = ()
    #: Roots of the other registered projects, read at each permission request.
    other_projects: Callable[[], tuple[Path, ...]] | None = None
    #: This project's own roots: its root, its worktrees folder and its meta dir.
    own_roots: tuple[Path, ...] = ()
    #: Directories no agent may write with Edit/Write (memory goes through the memory tools).
    protected_paths: tuple[Path, ...] = ()
    #: The user's memory repo: no agent of any role writes it with Edit/Write.
    user_memory_dir: Path | None = None
    #: The harness row to run (``claude-code``, ``opencode``, ...).
    harness: str | None = None
    #: The connection's own setup: the harness profile turns these into a command and an env.
    executable: str | None = None
    args: tuple[str, ...] = ()
    config_dir: str | None = None
    endpoint: str | None = None
    #: Extra session config options to set before the first prompt, by option id.
    config_options: dict[str, str | bool] = field(default_factory=dict)
    #: The session kind (``reasoning`` or ``worker``): what the engine enforces.
    kind: str | None = None
    #: Claude only: pass the env as per-session flag settings (``--settings``), which outrank
    #: the user's settings files. Used by every connection with its own endpoint.
    isolate_settings: bool = False
    #: Where the flag settings file goes (the chassis state dir); required when isolating.
    settings_dir: Path | None = None
    #: Reasoning effort for this session; Claude gets ``CLAUDE_CODE_EFFORT_LEVEL``, ACP the
    #: agent's own ``effort`` config option (a value the model does not offer is a warning).
    effort: str | None = None
    #: Claude only: the command Claude Code runs to get the credential (``apiKeyHelper``). Set
    #: when the key lives in the keyring or in the server's environment.
    api_key_helper: str | None = None
    #: Values to mask in errors and logs; never passed as arguments.
    secrets: tuple[str, ...] = ()
    #: The ``chassis project context`` block, the first prompt block of a new session.
    context_block: str | None = None
    #: The project is Restricted: harness config from the repo must not load.
    restricted: bool = False
    #: Restricted sessions may not read the repo's instruction files: this block goes first in
    #: the first prompt instead (every harness, non-headless).
    instructions_block: str | None = None
    #: A session that must use no tool at all (the memory extraction): the profile denies
    #: every tool by policy, on top of the permission handler that denies every request.
    no_tools: bool = False


@dataclass(frozen=True)
class PromptAttachment:
    """One file attached to a prompt: its session copy, type and size."""

    path: Path
    mime: str
    size: int


@dataclass(frozen=True)
class EngineMessage:
    """A complete event of the session, as a chassis event envelope (ACP payloads)."""

    data: dict[str, Any]


@dataclass(frozen=True)
class EngineDelta:
    """Incremental assistant text; never written to the run log."""

    text: str


EngineItem = EngineMessage | EngineDelta


@dataclass(frozen=True)
class PermissionRequest:
    """One permission request from an engine, as the approval flow needs it."""

    tool_name: str | None
    tool_input: dict[str, Any] | None
    tool_use_id: str | None
    #: ACP only: the options the agent offered (the answer must name one of them).
    options: tuple[dict[str, Any], ...] = ()
    #: ACP only: the ``ToolCallUpdate`` of the request, logged unchanged for the UI.
    tool_call: dict[str, Any] | None = None


@dataclass(frozen=True)
class PermissionDecision:
    """The session manager's answer to a permission request."""

    behavior: Literal["allow", "deny"]
    message: str = ""
    updated_input: dict[str, Any] | None = None
    #: ACP only: the offered ``optionId`` the user picked; ``None`` means cancelled.
    option_id: str | None = None


PermissionHandler = Callable[[PermissionRequest], Awaitable[PermissionDecision]]


@dataclass(frozen=True)
class SessionCapabilities:
    """What the agent of one live session advertised (ACP ``initialize`` and ``session/new``)."""

    fork: bool = False
    resume: bool = False
    load: bool = False
    list_sessions: bool = False
    system_prompt: bool = False
    mcp_http: bool = False
    #: The ids of the modes ``session/new`` offered.
    modes: tuple[str, ...] = ()
    prompt_queueing: bool = False
    #: The agent accepts image content blocks in a prompt (``promptCapabilities.image is True``).
    prompt_image: bool = False

    @classmethod
    def parse(
        cls, agent_caps: dict[str, Any] | None, modes: dict[str, Any] | None = None
    ) -> SessionCapabilities:
        """From the ``agentCapabilities`` of ``initialize`` and the ``modes`` of ``session/new``.

        A capability counts when the agent names it, as the protocol allows an empty object.
        """
        caps = agent_caps if isinstance(agent_caps, dict) else {}
        session = caps.get("sessionCapabilities")
        session = session if isinstance(session, dict) else {}
        mcp = caps.get("mcpCapabilities")
        prompt = caps.get("promptCapabilities")
        meta = caps.get("_meta")
        claude = meta.get("claudeCode") if isinstance(meta, dict) else None
        mode_ids = tuple(
            mode["id"]
            for mode in (modes.get("availableModes") if isinstance(modes, dict) else None) or ()
            if isinstance(mode, dict) and isinstance(mode.get("id"), str) and mode["id"]
        )
        return cls(
            fork=session.get("fork") is not None,
            resume=session.get("resume") is not None,
            load=caps.get("loadSession") is True,
            list_sessions=session.get("list") is not None,
            system_prompt=session.get("systemPrompt") is not None,
            mcp_http=isinstance(mcp, dict) and mcp.get("http") is True,
            modes=mode_ids,
            prompt_queueing=isinstance(claude, dict) and claude.get("promptQueueing") is True,
            prompt_image=isinstance(prompt, dict) and prompt.get("image") is True,
        )


class EngineSession(Protocol):
    """One live conversation with an engine subprocess."""

    @property
    def session_id(self) -> str | None:
        """The agent's own session id, once the session is open."""
        ...

    @property
    def applied_options(self) -> dict[str, str]:
        """Session config options chassis set (id -> value), e.g. ``{"effort": "high"}``."""
        ...

    @property
    def mcp_http_used(self) -> bool:
        """Whether the chassis tools reached the agent over MCP HTTP."""
        ...

    @property
    def spawn_ms(self) -> int | None:
        """Start timing in milliseconds: spawn to initialize."""
        ...

    @property
    def session_new_ms(self) -> int | None:
        """Start timing in milliseconds: ``session/new``."""
        ...

    @property
    def capabilities(self) -> SessionCapabilities: ...

    @property
    def mode_at_start(self) -> bool:
        """Whether a new permission mode only applies to a new process of the agent."""
        ...

    @property
    def reviewed(self) -> bool:
        """Whether Automatic runs under the agent's own reviewer right now."""
        ...

    @property
    def available_commands(self) -> tuple[dict[str, Any], ...]:
        """The slash commands the agent advertised at ``session/new``/``resume``."""
        ...

    def set_permission_handler(self, handler: PermissionHandler) -> None: ...

    def __aiter__(self) -> AsyncIterator[EngineItem]: ...

    async def send(self, text: str, attachments: Sequence[PromptAttachment] = ()) -> None: ...

    async def interrupt(self) -> None: ...

    async def set_permission_mode(self, mode: str) -> None: ...

    async def set_effort(self, effort: str) -> None: ...

    async def close(self) -> None: ...


class Engine(Protocol):
    """Factory for engine sessions."""

    async def start(self, config: EngineConfig) -> EngineSession: ...
