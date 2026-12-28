"""Ask any harness what it can do, without a prompt: the one probe behind models and capabilities.

One ``initialize`` and one ``session/new`` in a folder chassis owns, then, for each model the agent
advertises (a bounded number), the model option is set and the effort option read. Nothing is sent
to the model, so nothing is spent; the probe sessions stay in the agent's own history, which is why
the folder is one fixed place and not a temp dir per run.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..acp.jsonrpc import JsonRpcClient, StdioAgent
from ..core import userdirs
from ..runs.schemas import AgentCommand
from ..sessions.commands import parse_commands
from .acp_common import chassis_version
from .acp_settings import _select_values, find_option
from .adapters import ensure_adapter
from .base import EngineConfig, SessionCapabilities
from .harnesses import Harness
from .profiles import pick_profile
from .settingsfile import flag_settings_env

PROTOCOL_VERSION = 1
#: How many models the ACP effort loop may ask, when a probe session is the only source.
MAX_MODELS = 12
TIMEOUT_S = 20.0
#: How long a probe waits for an agent to advertise its slash commands after ``session/new``.
COMMANDS_WAIT_S = 2.0
DEFAULT_EFFORT = "default"


def probe_dir() -> Path:
    """The one folder probe sessions run in, created once under the user state dir."""
    return userdirs.neutral_dir()


@dataclass(frozen=True)
class HarnessFacts:
    """What one harness advertised on its last probe."""

    capabilities: SessionCapabilities = field(default_factory=SessionCapabilities)
    #: ``(id, label)`` in the agent's order; empty when it advertises no model option.
    models: tuple[tuple[str, str], ...] = ()
    #: The effort values of the models that offer any, ``default`` last.
    efforts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: The context window in tokens of the models whose agent says it.
    context_windows: dict[str, int] = field(default_factory=dict)
    #: The section each model is filed under by its agent ("OpenCode Go"), when it names one.
    sections: dict[str, str] = field(default_factory=dict)
    modes: tuple[str, ...] = ()
    #: The agent's own slash commands, filtered.
    commands: tuple[AgentCommand, ...] = ()
    #: The listing came from the harness's command fallback, not its own API.
    fallback: bool = False

    def as_dict(self) -> dict[str, Any]:
        caps = self.capabilities
        return {
            "capabilities": {
                "fork": caps.fork,
                "resume": caps.resume,
                "mcp_http": caps.mcp_http,
                "system_prompt": caps.system_prompt,
            },
            "models": [{"id": model, "label": label} for model, label in self.models],
            "efforts": {model: list(values) for model, values in self.efforts.items()},
            "context_windows": dict(self.context_windows),
            "sections": dict(self.sections),
            "modes": list(self.modes),
            "commands": [command.model_dump() for command in self.commands],
            "fallback": self.fallback,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HarnessFacts:
        """The inverse of :meth:`as_dict`; anything malformed is left out."""
        caps = data.get("capabilities")
        caps = caps if isinstance(caps, dict) else {}
        modes = tuple(m for m in data.get("modes") or () if isinstance(m, str))
        models = tuple(
            (row["id"], row["label"] if isinstance(row.get("label"), str) else row["id"])
            for row in data.get("models") or ()
            if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
        )
        efforts = {
            model: tuple(v for v in values if isinstance(v, str))
            for model, values in (data.get("efforts") or {}).items()
            if isinstance(model, str) and isinstance(values, list) and values
        }
        context_windows = {
            model: window
            for model, window in (data.get("context_windows") or {}).items()
            if isinstance(model, str)
            and isinstance(window, int)
            and not isinstance(window, bool)
            and window > 0
        }
        sections = {
            model: section
            for model, section in (data.get("sections") or {}).items()
            if isinstance(model, str) and isinstance(section, str) and section
        }
        commands = tuple(
            AgentCommand(
                name=row["name"],
                description=row["description"] if isinstance(row.get("description"), str) else "",
                hint=row["hint"] if isinstance(row.get("hint"), str) else None,
            )
            for row in data.get("commands") or ()
            if isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"]
        )
        return cls(
            capabilities=SessionCapabilities(
                fork=caps.get("fork") is True,
                resume=caps.get("resume") is True,
                mcp_http=caps.get("mcp_http") is True,
                system_prompt=caps.get("system_prompt") is True,
                modes=modes,
            ),
            models=models,
            efforts=efforts,
            context_windows=context_windows,
            sections=sections,
            modes=modes,
            commands=commands,
            fallback=data.get("fallback") is True,
        )


async def probe(
    harness: Harness,
    connection_env: dict[str, str],
    cwd: Path,
    *,
    executable: str | None = None,
    args: tuple[str, ...] = (),
    config_dir: str | None = None,
    endpoint: str | None = None,
    wanted: tuple[str, ...] = (),
    secrets: tuple[str, ...] = (),
) -> HarnessFacts:
    """Start the harness the way a session would, read what it advertises, then close it.

    *wanted* models are asked for their efforts first, so the ones a user checked are not lost
    behind a long list.
    """
    cwd.mkdir(parents=True, exist_ok=True)
    profile = pick_profile(harness.profile)
    config = EngineConfig(
        cwd=cwd,
        model="",
        permission_mode="default",
        env=dict(connection_env),
        harness=harness.id,
        executable=executable,
        args=args,
        config_dir=config_dir,
        endpoint=endpoint,
    )
    await ensure_adapter(harness)
    command, argv = profile.command(config, harness)
    config = replace(config, env={**config.env, **profile.connection_env(config, harness)})
    # Another endpoint never gets the user's own Anthropic key: as in a session, rivals are blank.
    own = flag_settings_env(config.env, {}) if endpoint else config.env
    env = {**os.environ, **own}
    env.update(profile.environment(config, env))
    announced: list[AgentCommand] = []
    commands_seen = asyncio.Event()

    async def on_notification(method: str, params: dict[str, Any]) -> None:
        if method != "session/update":
            return
        update = params.get("update")
        if not isinstance(update, dict):
            return
        if update.get("sessionUpdate") != "available_commands_update":
            return
        announced[:] = parse_commands(update.get("availableCommands"))
        commands_seen.set()

    client = JsonRpcClient(
        StdioAgent(command=command, args=argv, cwd=str(cwd), env=env, secrets=secrets),
        on_notification=on_notification,
    )
    try:
        await client.start()
        answer = await client.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "clientInfo": {"name": "chassis", "version": chassis_version()},
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                    "session": {"notices": {}},
                    "auth": {"terminal": False},
                    "elicitation": None,
                },
            },
            timeout=TIMEOUT_S,
        )
        capabilities = SessionCapabilities.parse(answer.get("agentCapabilities"))
        opened = await client.request(
            "session/new", {"cwd": str(cwd), "mcpServers": []}, timeout=TIMEOUT_S
        )
        if "availableCommands" in opened:
            announced[:] = parse_commands(opened.get("availableCommands"))
        elif announced == []:
            # The agent advertises its commands a moment after session/new; wait a little, not
            # forever (Claude, Codex and OpenCode all send the update right away).
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(COMMANDS_WAIT_S):
                    await commands_seen.wait()
        commands = tuple(announced)
        options = _options(opened.get("configOptions"))
        modes = SessionCapabilities.parse(None, opened.get("modes")).modes or tuple(
            _choices(options, "mode")
        )
        advertised = _choices(options, "model")
        listing = profile.list_models(command, env)
        models = tuple(
            (row.id, advertised.get(row.id, row.label or row.id)) for row in listing.models
        ) or tuple(advertised.items())
        efforts: dict[str, tuple[str, ...]] = {
            row.id: row.efforts for row in listing.models if row.efforts
        }
        context_windows: dict[str, int] = {
            row.id: row.context_window for row in listing.models if row.context_window is not None
        }
        sections: dict[str, str] = {row.id: row.section for row in listing.models if row.section}
        option = find_option(options, "model")
        session_id = opened.get("sessionId")
        # A listing that knows the efforts settles them for the models it lists: asking a session
        # per model is what that listing exists to save, and the extra ids an agent advertises
        # besides it (Claude's context variants) are not offered here anyway.
        settled = any(row.efforts is not None for row in listing.models)
        if not settled and option is not None and isinstance(session_id, str):
            order = [
                *(m for m in wanted if m in advertised),
                *(m for m in advertised if m not in wanted),
            ]
            for model in order[:MAX_MODELS]:
                levels = await _efforts_of(client, session_id, option, model)
                if levels:
                    efforts[model] = levels
        return HarnessFacts(
            capabilities=replace(capabilities, modes=modes),
            models=models,
            efforts=efforts,
            context_windows=context_windows,
            sections=sections,
            modes=modes,
            commands=commands,
            fallback=listing.fallback,
        )
    finally:
        await client.close()


async def _efforts_of(
    client: JsonRpcClient, session_id: str, model_option: dict[str, Any], model: str
) -> tuple[str, ...]:
    """The effort values after setting *model*; a model that cannot be set has none."""
    try:
        changed = await client.request(
            "session/set_config_option",
            {"sessionId": session_id, "configId": model_option.get("id"), "value": model},
            timeout=TIMEOUT_S,
        )
    except Exception:  # noqa: BLE001 - one bad model never loses the others
        return ()
    values = tuple(_choices(_options(changed.get("configOptions")), "effort"))
    if not values:
        return ()
    return (*(v for v in values if v != DEFAULT_EFFORT), DEFAULT_EFFORT)


def _options(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _choices(options: list[dict[str, Any]], key: str) -> dict[str, str]:
    """``value -> name`` of the select option *key*; empty when the agent has none."""
    option = find_option(options, key)
    return _select_values(option) if option is not None else {}
