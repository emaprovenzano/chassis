"""Connections: the data, the connections.toml reader and the secret references."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core import userdirs
from ..core.procs import python_module
from ..engines.base import HARNESS_DEFAULT


def default_connections_file() -> Path:
    """The user's connections file; it follows ``XDG_CONFIG_HOME``."""
    return userdirs.connections_file()


DEEPSEEK_MODEL = "deepseek-v4-flash"
DEFAULT_CONTEXT_WINDOW = 200_000
LARGE_CONTEXT_WINDOW = 1_000_000
DEEPSEEK_CONTEXT_WINDOW = 128_000


class ConnectionRequestError(Exception):
    """A connection request that cannot be served, with the HTTP status the route answers."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class UnknownConnection(LookupError):
    """Raised when a connection id has no entry."""


class ConnectionUnavailable(RuntimeError):
    """Raised when a connection cannot start because its key is missing."""


@dataclass(frozen=True)
class Connection:
    """One setup of a harness: executable, env, config dir, endpoint and where the key lives."""

    id: str
    label: str
    #: The id of the harness row (``claude-code``, ``opencode``, ``custom-acp``, ...).
    harness: str
    models: tuple[str, ...] = ()
    #: ``[connections.<id>] enabled``: ``True`` once added through the wizard, ``False`` when
    #: removed, ``None`` for a built-in connection the file does not mention.
    enabled: bool | None = None
    #: Replaces the harness command (or, for Claude Code, names the ``claude`` to drive).
    executable: str | None = None
    args: tuple[str, ...] = ()
    #: The directory the harness reads its configuration from.
    config_dir: str | None = None
    #: Another API server for the harness (Claude Code only): the base URL, never credentials.
    endpoint: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    #: Where the key lives: ``{"keyring": connection_id}`` or ``{"command": "..."}``.
    #: A reference only: the value is in the keyring or behind the command, never here.
    secret: dict[str, str] = field(default_factory=dict)
    #: The user's default for a new session on this connection; ``None`` = not set.
    default_model: str | None = None
    default_effort: str | None = None
    #: Extra session config options, by option id (e.g. ``thought_level``).
    config_options: dict[str, str | bool] = field(default_factory=dict)
    #: The reasoning effort values each model advertises (from the save-time probe).
    efforts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    context_windows: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ConnectionRuntime:
    """Resolved spawn-time environment plus the secret values to redact."""

    env: dict[str, str]
    secrets: tuple[str, ...]


def is_isolated(connection: Connection) -> bool:
    """Whether the connection points its harness at another endpoint (so it must be isolated)."""
    return bool(connection.endpoint)


def is_subscription(connection: Connection) -> bool:
    """Claude Code on its own account: its models and levels come from the ``claude`` CLI."""
    return connection.harness == "claude-code" and not connection.endpoint


#: An endpoint whose host is this one has a balance (the usage source of DeepSeek).
BALANCE_HOST = "api.deepseek.com"

#: The effort levels Claude Code documents for the subscription, used only when the probe fails:
#: the real list comes from the initialize answer.
DOCUMENTED_EFFORTS: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max", "default")

BUILTIN_CONNECTIONS: dict[str, Connection] = {
    "claude-pro": Connection(
        id="claude-pro",
        label="Claude Pro",
        harness="claude-code",
        enabled=True,
    ),
    # The models come from `opencode models` (discovery, cached).
    "opencode": Connection(
        id="opencode",
        label="OpenCode",
        harness="opencode",
    ),
}


def default_context_window(model: str) -> int:
    """Context window for *model* when no connection config overrides it."""
    if model.endswith("[1m]"):
        return LARGE_CONTEXT_WINDOW
    if model == DEEPSEEK_MODEL:
        return DEEPSEEK_CONTEXT_WINDOW
    return DEFAULT_CONTEXT_WINDOW


def load_connections(path: Path) -> dict[str, Connection]:
    connections = dict(BUILTIN_CONNECTIONS)
    document = _read_toml(path)
    raw = document.get("connections")
    if not isinstance(raw, dict):
        return connections
    for connection_id, values in raw.items():
        if not isinstance(connection_id, str) or not isinstance(values, dict):
            continue
        connections[connection_id] = _merge_connection(
            connection_id, connections.get(connection_id), values
        )
    return connections


def _merge_connection(
    connection_id: str,
    base: Connection | None,
    values: dict[str, Any],
) -> Connection:
    label = _string(values.get("label"), base.label if base is not None else connection_id)
    harness = _string(values.get("harness"), base.harness if base is not None else "claude-code")
    models = _strings(values.get("models"), base.models if base is not None else ())
    env = _string_map(values.get("env"))
    secret = _secret_ref(_string_map(values.get("secret")))
    if base is not None:
        env = {**base.env, **env}
    windows = _int_map(values.get("context_windows"))
    if base is not None:
        windows = {**base.context_windows, **windows}
    options = _options_map(values.get("config_options"))
    if base is not None:
        options = {**base.config_options, **options}
    raw_enabled = values.get("enabled")
    enabled: bool | None = (
        raw_enabled if isinstance(raw_enabled, bool) else (base.enabled if base else None)
    )
    return Connection(
        id=connection_id,
        label=label,
        harness=harness,
        models=models,
        enabled=enabled,
        executable=_string(values.get("executable"), "") or None,
        args=_strings(values.get("args"), base.args if base is not None else ()),
        config_dir=_string(values.get("config_dir"), "") or None,
        endpoint=_string(values.get("endpoint"), "") or None,
        env=env,
        secret=secret,
        default_model=_string(values.get("default_model"), "") or None,
        default_effort=_string(values.get("default_effort"), "") or None,
        config_options=options,
        efforts=_efforts_map(values.get("efforts")),
        context_windows=windows,
    )


def file_stamp(path: Path) -> tuple[int, int] | None:
    """Change marker for *path*: modified time and size, ``None`` when it does not exist."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def shell_command_for_variable(name: str) -> str:
    """The command that prints an environment variable of the user's shell .

    ``printenv`` only sees the environment chassis was started with; a login shell reads the
    user's connection, so a variable added after the start is there too. Windows has no login shell
    worth spawning for this: ``cmd /c echo`` prints the variable it inherited.
    """
    if os.name == "nt":
        return f"cmd /c echo %{name}%"
    return f"bash -lc 'printf %s \"${name}\"'"


def secret_source(connection: Connection) -> str | None:
    """``keyring``, ``command`` or ``None``."""
    if connection.secret.get("keyring"):
        return "keyring"
    if connection.secret.get("command"):
        return "command"
    return None


def secret_command(connection: Connection) -> str | None:
    """The user's own command, when that is where the key lives (never a value)."""
    return connection.secret.get("command") or None


def secret_reference(connection: Connection) -> dict[str, str]:
    """What goes to a probe child: the reference, never a value."""
    if connection.secret.get("keyring"):
        return {"keyring": connection.secret["keyring"]}
    if connection.secret.get("command"):
        return {"command": connection.secret["command"]}
    return {}


def key_helper_command(connection_id: str) -> str:
    """The command Claude Code runs for a key: the chassis executable, absolute, no PATH.

    ``sys.executable`` is the interpreter chassis itself runs on, so the helper resolves the same
    environment, the same ``connections.toml`` and the same keyring as the server.
    """
    if os.name == "nt":
        # Always double-quoted: Git Bash would eat the backslashes of an unquoted path, cmd is fine.
        rest = subprocess.list2cmdline(["-P", "-m", "chassis", "key-helper", connection_id])
        return f'"{sys.executable}" {rest}'
    return shlex.join(python_module("chassis", "key-helper", connection_id))


def _string(value: Any, default: str) -> str:
    return value if isinstance(value, str) and value else default


def _strings(value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(item for item in value if isinstance(item, str) and item)
    return default


def _secret_ref(secret: dict[str, str]) -> dict[str, str]:
    """One reference shape for every file: the keyring, or the user's command."""
    if secret.get("keyring"):
        return {"keyring": secret["keyring"]}
    if secret.get("command"):
        return {"command": secret["command"].strip()}
    return {}


def _string_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {
        key: item for key, item in value.items() if isinstance(key, str) and isinstance(item, str)
    }


def _int_map(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {
        key: item
        for key, item in value.items()
        if isinstance(key, str)
        and isinstance(item, int)
        and not isinstance(item, bool)
        and item > 0
    }


def _options_map(value: Any) -> dict[str, str | bool]:
    """ACP session config options: string values and booleans only."""
    if not isinstance(value, dict):
        return {}
    return {
        key: item
        for key, item in value.items()
        if isinstance(key, str) and isinstance(item, (str, bool))
    }


def info_efforts(
    connection: Connection, probed: dict[str, tuple[str, ...]] | None = None
) -> dict[str, list[str]]:
    """The saved levels, else what the last probe advertised. Claude Code on its account with
    neither keeps the documented list instead of losing its effort selector."""
    found = {model: v for model, v in {**(probed or {}), **connection.efforts}.items() if v}
    if not found and is_subscription(connection):
        found = {model: DOCUMENTED_EFFORTS for model in connection.models}
    return {model: _without_default(values) for model, values in found.items()}


def _without_default(values: tuple[str, ...]) -> list[str]:
    """*values* without the harness's ``default`` entry, unless it is the only one."""
    return [v for v in values if v != HARNESS_DEFAULT] or list(values)


def without_default_model(models: tuple[str, ...]) -> list[str]:
    """*models* without the harness's own ``default`` entry (Claude's "Default (recommended)")."""
    return [model for model in models if model != HARNESS_DEFAULT]


def _efforts_map(value: Any) -> dict[str, tuple[str, ...]]:
    """``efforts = { "<model>" = ["low", "high"] }`` from the connection."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, tuple[str, ...]] = {}
    for model, values in value.items():
        if isinstance(model, str) and isinstance(values, list):
            # an empty list is kept: the probe was asked and the model has no levels
            result[model] = tuple(item for item in values if isinstance(item, str) and item)
    return result
