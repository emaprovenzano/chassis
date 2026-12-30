"""What is special to one harness, behind plain hooks that do nothing by default.

A profile is created per session (it may hold the files that session made). The ACP session
calls the hooks at fixed points; it never asks which harness it talks to.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...core.procs import ExecutableNotFound, resolve_executable
from ...sessions.constants import PERMISSION_MODES
from ..acp_common import AcpStartError
from ..adapters import adapter_command
from ..base import EngineConfig, SessionCapabilities
from ..harnesses import Harness


@dataclass(frozen=True)
class ListedModel:
    """One model a harness lists on its own, with what that listing says about it."""

    id: str
    #: The agent's own display name; empty = the id.
    label: str = ""
    #: The effort values the model takes, ``default`` last. ``None`` = the listing does not say,
    #: so a probe session is asked.
    efforts: tuple[str, ...] | None = None
    #: Context window in tokens, when the listing says.
    context_window: int | None = None
    #: The section the agent files it under ("OpenCode Go"), empty when it names none.
    section: str = ""


@dataclass(frozen=True)
class ModelListing:
    """What a harness's own model listing said: the models, in the agent's order."""

    models: tuple[ListedModel, ...] = ()
    #: The listing is a command fallback with no sections or names.
    fallback: bool = False


def denied_roots(config: EngineConfig) -> tuple[Path, ...]:
    """The user's memory and the other registered projects: no session edits them."""
    paths = [] if config.user_memory_dir is None else [config.user_memory_dir]
    if config.other_projects is None:
        return tuple(paths)
    own = [
        Path(os.path.realpath(path)) for path in (config.cwd, *config.own_roots, *config.read_roots)
    ]
    for root in config.other_projects():
        resolved = Path(os.path.realpath(root))
        # Skipped when it holds this project, or sits inside it: the guard allows both.
        if any(path.is_relative_to(resolved) or resolved.is_relative_to(path) for path in own):
            continue
        paths.append(resolved)
    return tuple(paths)


class HarnessProfile:
    """The defaults: an ACP agent with no quirks."""

    #: The permission mode is read once, at the start: a new mode needs a new process.
    mode_at_start = False
    #: The profile's own policy denies every tool of a session without tools (``config.no_tools``).
    enforces_no_tools = False
    #: The agent reads project settings a Restricted project must not load (the generic refusal).
    refuses_repo_config = False

    def command(self, config: EngineConfig, harness: Harness) -> tuple[str, tuple[str, ...]]:
        """The program to spawn and its arguments: the connection's executable replaces the
        harness's own."""
        if config.executable:
            return config.executable, tuple(config.args)
        if harness.package:
            return adapter_command(harness), harness.args
        if not harness.command:
            raise AcpStartError(
                f"{harness.label} has no command: set `executable` in the connection"
            )
        return harness.command, harness.args

    def connection_env(self, config: EngineConfig, harness: Harness) -> dict[str, str]:
        """What the connection adds to the env: its config dir, under the harness's variable, and
        the path of the user's own CLI when the row names one (a missing CLI is ``requires``')."""
        env: dict[str, str] = {}
        if config.config_dir and harness.config_dir_env:
            env[harness.config_dir_env] = config.config_dir
        if harness.binary_env and harness.binary:
            with contextlib.suppress(ExecutableNotFound):
                env[harness.binary_env] = resolve_executable(harness.binary)
        return env

    def environment(self, config: EngineConfig, env: dict[str, str]) -> dict[str, str]:
        """Extra process env, on top of *env* (the process env plus the connection's)."""
        return {}

    def session_params(
        self, config: EngineConfig, capabilities: SessionCapabilities
    ) -> dict[str, Any]:
        """Extra fields of ``session/new``, ``load``, ``resume`` and ``fork``."""
        return {}

    def model_in_params(self, config: EngineConfig) -> bool:
        """Whether :meth:`session_params` carries the model, so no config option is set for it."""
        return False

    def prompt_in_params(self, config: EngineConfig, capabilities: SessionCapabilities) -> bool:
        """Whether :meth:`session_params` carries the system prompt, so it is not sent as text."""
        return False

    def mode_id(self, mode: str, modes: tuple[str, ...]) -> str | None:
        """The agent's own id for a chassis permission mode, or ``None`` to use the generic rule."""
        return None

    def review_mode_id(self, modes: tuple[str, ...]) -> str | None:
        """The agent's own mode that sends risky actions to a reviewer model, when it has one."""
        return None

    def own_tool(self, tool_call: dict[str, Any] | None) -> str | None:
        """The chassis tool this call runs, when the agent wraps MCP calls in a tool of its own."""
        return None

    def permission_modes(self, modes: tuple[str, ...]) -> tuple[str, ...]:
        """The chassis permission modes this agent really has, in ``PERMISSION_MODES`` order.

        ``default`` and ``auto`` are always there (chassis answers the requests itself);
        ``acceptEdits`` only where the profile maps it to a real mode.
        """
        available: list[str] = []
        for mode in PERMISSION_MODES:
            if mode in ("default", "auto") or (
                mode == "acceptEdits" and self.mode_id(mode, modes) is not None
            ):
                available.append(mode)
        return tuple(available)

    def rate_limits(self, update: dict[str, Any]) -> list[dict[str, Any]]:
        """The rate-limit lines carried by one ``session/update``."""
        return []

    def cleanup(self) -> None:
        """Remove the files this session made."""

    def list_models(self, command: str, env: dict[str, str]) -> ModelListing:
        """A faster model listing than a probe session, when the harness has one; else empty.

        *command* is the program the session would start and *env* its environment (the
        connection's included), so the listing asks the same agent the session will run.
        """
        return ModelListing()
