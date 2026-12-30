"""Connections: harness, models and the environment used to spawn them.

Built-in connections can be overridden from ``~/.config/chassis/connections.toml``:

    [connections.deepseek]
    label = "DeepSeek"
    harness = "claude-code"
    endpoint = "https://api.deepseek.com/anthropic"
    models = ["deepseek-v4-flash"]
    default_model = "deepseek-v4-flash"
    secret = { keyring = "deepseek" }

``env`` holds literal environment values; the key lives in the system keyring or behind the
user's own command. Secret values are never part of :meth:`ConnectionCatalog.info`.
"""

from __future__ import annotations

import builtins
import logging
import os
import shlex
import shutil
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from ..core import logs
from ..engines.auth_errors import login_state_error
from ..engines.harnesses import Harness, HarnessTable, load_harnesses
from ..engines.probe import HarnessFacts
from ..engines.profiles import HarnessProfile, pick_profile
from ..runs.schemas import AgentCommand
from ..sessions.schemas import PermissionModeName
from .connection import (
    Connection,
    ConnectionRuntime,
    ConnectionUnavailable,
    UnknownConnection,
    default_connections_file,
    default_context_window,
    file_stamp,
    info_efforts,
    is_isolated,
    key_helper_command,
    load_connections,
    secret_command,
    secret_source,
    without_default_model,
)
from .facts import FactsCache
from .login import OK as LOGIN_OK
from .models_snapshot import ModelsSnapshot

_DEFAULT_HARNESSES: HarnessTable | None = None
_DEFAULT_FACTS: FactsCache | None = None


def _default_harnesses() -> HarnessTable:
    global _DEFAULT_HARNESSES
    if _DEFAULT_HARNESSES is None:
        _DEFAULT_HARNESSES = load_harnesses()
    return _DEFAULT_HARNESSES


def _default_facts() -> FactsCache:
    global _DEFAULT_FACTS
    if _DEFAULT_FACTS is None:
        _DEFAULT_FACTS = FactsCache()
    return _DEFAULT_FACTS


def _quote_path(path: str) -> str:
    """*path* quoted for a terminal the user pastes the command into.

    POSIX shells take single quotes; cmd.exe does not, while double quotes work in cmd and
    PowerShell alike.
    """
    if os.name == "nt":
        return f'"{path}"' if any(c.isspace() for c in path) else path
    return shlex.quote(path)


class ConnectionCapabilities(BaseModel):
    """What the agent of a connection advertised on its last probe; the UI hides what it lacks."""

    fork: bool = False
    resume: bool = False
    mcp_http: bool = False
    system_prompt: bool = False
    modes: list[str] = []
    #: The chassis permission modes the agent really has, in ``PERMISSION_MODES`` order.
    permission_modes: list[PermissionModeName] = ["default"]
    #: ``policy`` = the agent's own permission rules plus the chassis check on every edit it
    #: asks about: policy, not a sandbox. ``none`` = the agent has no permission modes to ask by.
    write_guard: Literal["policy", "none"] = "policy"
    #: Automatic uses the agent's own reviewer mode (never for a connection with its own endpoint).
    auto_review: bool = False


def capabilities_of(
    facts: HarnessFacts | None, profile: HarnessProfile, *, isolated: bool = False
) -> ConnectionCapabilities:
    """The capabilities of a probe; before the first one the conservative default (no fork)."""
    if facts is None:
        return ConnectionCapabilities()
    caps = facts.capabilities
    return ConnectionCapabilities(
        fork=caps.fork,
        resume=caps.resume,
        mcp_http=caps.mcp_http,
        system_prompt=caps.system_prompt,
        modes=list(facts.modes),
        permission_modes=list(profile.permission_modes(facts.modes)),
        write_guard="policy" if facts.modes else "none",
        auto_review=not isolated and profile.review_mode_id(facts.modes) is not None,
    )


class ConnectionInfo(BaseModel):
    """Public connection description; never contains env values or secrets."""

    id: str
    label: str
    harness: str
    harness_label: str
    #: The enabled models: a session can start on one of these.
    models: list[str]
    #: Every model the connection can offer: the model picker lists these.
    available_models: list[str]
    #: What the agent lists now (its live or saved listing); ``None`` = never asked.
    offered_models: list[str] | None = None
    available: bool
    reason: str | None = None
    #: What the harness can do; the UI hides Fork and labels a policy-only write guard.
    capabilities: ConnectionCapabilities
    harness_verified: bool = False
    harness_installed: bool = True
    docs_url: str | None = None
    #: The effort values each model advertises (empty when unknown).
    efforts: dict[str, list[str]] = {}
    #: Another API server for the harness: the base URL (never credentials).
    endpoint: str | None = None
    executable: str | None = None
    config_dir: str | None = None
    #: Where the key lives: ``keyring``, ``command`` (the user's own command) or ``None``. The
    #: value is never part of the response.
    secret_source: str | None = None
    #: ``command`` only: the command to show in the edit modal (it is the user's, not a secret).
    secret_command: str | None = None
    #: The user's default model and effort for a new session; ``None`` = not set.
    default_model: str | None = None
    default_effort: str | None = None
    #: The list comes from the last saved discovery because the harness could not be asked.
    models_stale: bool = False
    #: Display names by model id, as the agent advertised them.
    model_labels: dict[str, str] = {}
    #: The section each model is filed under by its agent ("OpenCode Go").
    model_sections: dict[str, str] = {}
    #: The agent's own login when its last model listing failed for it: ``signed_out`` or
    #: ``expired``; empty when the listing failed for another reason or did not fail.
    login_state: str = ""
    #: The command that signs the agent in again.
    login_hint: str = ""
    #: The agent's own slash commands, from its last probe.
    commands: list[AgentCommand] = []


class ConnectionCatalog:
    """Load connections and resolve their spawn-time environment."""

    def __init__(
        self,
        connections_file: Path | None = None,
        *,
        harnesses: HarnessTable | None = None,
        facts: FactsCache | None = None,
        models_snapshot: ModelsSnapshot | None = None,
    ) -> None:
        self.connections_file = Path(connections_file or default_connections_file()).expanduser()
        self._connections = load_connections(self.connections_file)
        self._stamp = file_stamp(self.connections_file)
        self._harnesses = harnesses if harnesses is not None else _default_harnesses()
        self._facts = facts if facts is not None else _default_facts()
        self._snapshot = models_snapshot if models_snapshot is not None else ModelsSnapshot()
        self._live: dict[str, HarnessFacts] = {}
        #: Connections asked at least once and not answering: their saved list is marked stale.
        self._failed: set[str] = set()
        #: Connections whose last model listing failed because of the agent's login.
        self._login: dict[str, str] = {}
        #: The last offline login state each harness's own status command gave.
        self._harness_logins: dict[str, str] = {}
        #: Bumped when a refresh changes a list; the event stream carries it to the UI.
        self.models_version = 0
        self._refresh_lock = threading.Lock()
        self._refreshing = False

    def harness_table(self) -> HarnessTable:
        """The harness table, for the harnesses list in Settings."""
        return self._harnesses

    def refresh(self) -> None:
        """Re-read ``connections.toml`` when it changed on disk; no server restart needed."""
        stamp = file_stamp(self.connections_file)
        if stamp != self._stamp:
            self._connections = load_connections(self.connections_file)
            self._stamp = stamp
            logs.event(
                "connections",
                "catalog.reload",
                level=logs.AI_SUPP,
                connections=len(self._connections),
                file=str(self.connections_file),
            )

    def get(self, connection_id: str) -> Connection:
        """Return the connection for *connection_id* or raise :class:`UnknownConnection`."""
        self.refresh()
        try:
            return self._connections[connection_id]
        except KeyError:
            raise UnknownConnection(connection_id) from None

    def list(self) -> list[ConnectionInfo]:
        """Configured connections with their availability, secrets omitted.

        A connection is configured when its table sets ``enabled = true`` (or it is a built-in one
        the file does not turn off), or when its old key-file variables are present.
        """
        self.refresh()
        return [
            self.info(connection)
            for connection in self._connections.values()
            if self.is_configured(connection)
        ]

    def connections(self) -> builtins.list[Connection]:
        """Return every connection, including the internal usage source."""
        self.refresh()
        return list(self._connections.values())

    def is_configured(self, connection: Connection) -> bool:
        """Whether *connection* is offered in the UI (see :meth:`list`)."""
        return connection.enabled is True

    def first_choice(self) -> tuple[str, str] | None:
        """The first enabled model of the first available connection.

        Without per-kind defaults there is still one place where nobody chose a model (a session
        created without one, the memory flush). It is this, in the same order the UI lists them.
        """
        for connection in self._connections.values():
            if not self.is_configured(connection):
                continue
            if not self.info(connection).available:
                continue
            models = self.models(connection.id)
            if models:
                return connection.id, models[0]
            if not connection.endpoint and self._known(connection.id) is not None:
                return connection.id, ""  # a harness without a model option: it decides
        return None

    def models(self, connection_id: str) -> tuple[str, ...]:
        """Effective models of a connection: its own list, else the last discovery.

        Reading a list never starts an agent: the lists are asked once at server
        start, from the manual refresh and after a CLI update.
        """
        self.refresh()
        connection = self._connections.get(connection_id)
        if connection is None:
            return ()
        if connection.models:
            return connection.models
        return self._discovered(connection)

    def offered_models(self, connection_id: str) -> tuple[str, ...] | None:
        """The models the agent lists now: its live listing or the saved one.

        ``None`` when the agent was never asked (no live answer and no snapshot), so a picker
        keeps the connection's own list; an empty tuple means it offered none.
        """
        self.refresh()
        connection = self._connections.get(connection_id)
        if connection is None:
            return None
        # Another endpoint's list is the one the connection was given: the agent's own says
        # nothing about the server it points at.
        if connection.endpoint:
            return connection.models
        facts = self._known(connection_id)
        return tuple(model for model, _ in facts.models) if facts is not None else None

    def available_models(self, connection_id: str) -> tuple[str, ...]:
        """Every model the connection can offer, for the model picker.

        What the agent lists now plus what is enabled, so a model that disappeared from its list
        is still visible and can be checked off. A connection to another endpoint offers the list
        it was given.
        """
        self.refresh()
        connection = self._connections.get(connection_id)
        if connection is None:
            return ()
        found = [*connection.models, *self._discovered(connection)]
        return tuple(dict.fromkeys(found))

    def forget_discovery(self, connection_id: str) -> None:
        """Ask a harness again on the next read (the wizard's check, a save)."""
        self._facts.forget(connection_id)

    def model_labels(self, connection_id: str) -> dict[str, str]:
        """Display names by model id, as the agent advertised them; {} = show the id."""
        facts = self._known(connection_id)
        connection = self._connections.get(connection_id)
        if facts is None or connection is None or connection.endpoint:
            return {}
        return {model: label for model, label in facts.models if label != model}

    def model_sections(self, connection_id: str) -> dict[str, str]:
        """The section each model is filed under ("OpenCode Go"), as the agent writes it."""
        facts = self._known(connection_id)
        connection = self._connections.get(connection_id)
        if facts is None or connection is None or connection.endpoint:
            return {}
        return dict(facts.sections)

    def discover(self, connection: Connection, wanted: tuple[str, ...] = ()) -> HarnessFacts | None:
        """Probe the harness of a connection, saved or not, now (blocking).

        A failed probe keeps the last good facts. *wanted* models get their efforts read first.
        """
        facts = self._ask(connection, wanted)
        self._remember(connection, facts)
        return facts

    def models_stale(self, connection_id: str) -> bool:
        """Whether the list shown is the saved one, not a fresh discovery."""
        if connection_id not in self._failed:
            return False
        connection = self._connections.get(connection_id)
        return connection is not None and bool(self._discovered(connection))

    # --- background discovery ---

    def refresh_models_in_background(self) -> None:
        """Ask the connections for their models in a thread, if none is running.

        Nothing waits on it: the lists keep serving the last good answer meanwhile. Called once
        at server start, never by reading a list.
        """
        with self._refresh_lock:
            if self._refreshing:
                return
            self._refreshing = True
        threading.Thread(target=self._refresh_job, name="chassis-models", daemon=True).start()

    def _refresh_job(self) -> None:
        try:
            self.refresh_models()
        except Exception as exc:  # noqa: BLE001 - a failed refresh never breaks the server
            logs.event("connections", "models.refresh_failed", level=logs.AI_SUPP, error=str(exc))
        finally:
            with self._refresh_lock:
                self._refreshing = False

    def refresh_models(self, connection_id: str | None = None) -> bool:
        """Ask the connections now (blocking: run it in a thread). ``True`` when all answered.

        A failure never replaces the last good facts.
        """
        self.refresh()
        answered = True
        for connection in list(self._connections.values()):
            if connection_id is not None and connection.id != connection_id:
                continue
            if connection_id or self.is_configured(connection):
                answered = self.discover(connection) is not None and answered
        return answered

    def refresh_harness_models(self, harness_id: str) -> bool:
        """Ask every configured connection of *harness_id* again (after a CLI update)."""
        self.refresh()
        answered = True
        for connection in list(self._connections.values()):
            if connection.harness == harness_id and self.is_configured(connection):
                answered = self.discover(connection) is not None and answered
        return answered

    def _ask(self, connection: Connection, wanted: tuple[str, ...]) -> HarnessFacts | None:
        harness = self._harnesses.find(connection.harness)
        if harness is None:
            return None
        request: dict[str, Any] = {
            "harness": harness.id,
            "executable": connection.executable,
            "args": list(connection.args),
            "config_dir": connection.config_dir,
            "endpoint": connection.endpoint,
            "connection": connection.id,
            "wanted": list(wanted or connection.models),
        }
        return self._facts.get(connection.id, request)

    def _remember(self, connection: Connection, facts: HarnessFacts | None) -> None:
        if facts is None:
            self._failed.add(connection.id)
            state = login_state_error(self._facts.error(connection.id))
            if state is not None:
                self._login[connection.id] = state
            return
        self._failed.discard(connection.id)
        self._login.pop(connection.id, None)
        if facts.fallback:
            # The command fallback names no section: keep what a good probe learned.
            facts = self._keep_saved_sections(connection.id, facts)
            logs.event(
                "connections",
                "models.fallback_used",
                level=logging.INFO,
                connection=connection.id,
                harness=connection.harness,
            )
        if facts != self._live.get(connection.id):
            self._live[connection.id] = facts
            self.models_version += 1
            self._snapshot.record(connection.id, facts)

    def _keep_saved_sections(self, connection_id: str, facts: HarnessFacts) -> HarnessFacts:
        """The sections of the saved snapshot, for the models *facts* still lists."""
        saved = self._known(connection_id)
        if saved is None or not saved.sections:
            return facts
        kept = {
            model: saved.sections[model] for model, _ in facts.models if model in saved.sections
        }
        return replace(facts, sections={**kept, **facts.sections}) if kept else facts

    def login_state(self, connection_id: str) -> str | None:
        """``signed_out``/``expired`` when the listing failed for the login, else ``None``."""
        return self._login.get(connection_id)

    def login_came_back(self, harness_id: str, state: str) -> bool:
        """Remember the offline login state *state* this harness just gave; ``True`` when it
        changed from a previous answer that was not ``ok`` to ``ok``.

        Claude Code lists its models while signed out, so its listing never fails for the login:
        the status command is the only sign a sign-in happened, and the models must be asked for
        again then. A first answer is a baseline, not a return.
        """
        previous = self._harness_logins.get(harness_id)
        self._harness_logins[harness_id] = state
        return state == LOGIN_OK and previous is not None and previous != LOGIN_OK

    def login_error(self, connection_id: str) -> str | None:
        """The raw text of the last failed listing (the login sentence is built from it)."""
        return self._facts.error(connection_id)

    def _known(self, connection_id: str) -> HarnessFacts | None:
        """The last probe of a connection: this run's answer, else the saved one."""
        return self._live.get(connection_id) or self._snapshot.facts(connection_id)

    def _discovered(self, connection: Connection) -> tuple[str, ...]:
        """The models the harness listed; never asks here. A connection to another endpoint has
        its own list: what the agent offers is not what that server serves."""
        if connection.endpoint or self._harnesses.find(connection.harness) is None:
            return ()
        facts = self._known(connection.id)
        return tuple(model for model, _ in facts.models) if facts is not None else ()

    def _probed_efforts(self, connection: Connection) -> dict[str, tuple[str, ...]]:
        """The levels the harness advertised on its last probe (none for another endpoint)."""
        facts = None if connection.endpoint else self._known(connection.id)
        return dict(facts.efforts) if facts is not None else {}

    def _probed_context_windows(self, connection: Connection) -> dict[str, int]:
        """The context windows the harness advertised on its last probe (none for an endpoint)."""
        facts = None if connection.endpoint else self._known(connection.id)
        return dict(facts.context_windows) if facts is not None else {}

    def efforts(self, connection_id: str, model: str) -> tuple[str, ...]:
        """Effort values the harness advertised for *model* (empty when unknown)."""
        self.refresh()
        connection = self._connections.get(connection_id)
        if connection is None:
            return ()
        return connection.efforts.get(model, ())

    def context_window(self, connection_id: str, model: str) -> int:
        """Context window in tokens for *model*: the connection's, the agent's, else the guess."""
        self.refresh()
        connection = self._connections.get(connection_id)
        if connection is not None:
            if model in connection.context_windows:
                return connection.context_windows[model]
            window = self._probed_context_windows(connection).get(model)
            if window is not None:
                return window
        return default_context_window(model)

    def resume_command(
        self, connection_id: str, engine_session_id: str | None, cwd: str
    ) -> tuple[str | None, str | None]:
        """The harness of a connection and the command that continues a session in its own CLI.

        ``None`` for the command when the harness has none, or when the connection points it at
        another endpoint (a plain CLI would talk to the vendor, not to that server).
        """
        connection = self._connections.get(connection_id)
        if connection is None:
            return None, None
        harness = self._harnesses.find(connection.harness)
        if harness is None or not harness.resume_command or connection.endpoint:
            return connection.harness, None
        if not engine_session_id:
            return connection.harness, None
        return connection.harness, harness.resume_command.format(
            id=engine_session_id, cwd=_quote_path(cwd)
        )

    def missing(self, connection: Connection, harness: Harness) -> builtins.list[str]:
        """What is not on this machine: the harness's required commands, or the connection's own.

        ``executable`` replaces the first required command, the program the harness is.
        """
        required = list(harness.requires)
        if connection.executable:
            required = [connection.executable, *required[1:]]
        return [name for name in required if shutil.which(name) is None]

    def info(self, connection: Connection) -> ConnectionInfo:
        """Return the public description of *connection*."""
        available = True
        reason: str | None = None
        harness = self._harnesses.find(connection.harness)
        missing: builtins.list[str] = []
        if harness is None:
            available = False
            reason = f"unknown harness {connection.harness!r}: pick one in Settings > Connections"
        else:
            missing = self.missing(connection, harness)
            if not connection.executable and not harness.command:
                available = False
                reason = f"no executable for {harness.label}: set `executable` in the connection"
            elif missing:
                available = False
                reason = f"{harness.label} is not installed: {', '.join(missing)} not found on PATH"
        models = without_default_model(self.models(connection.id))
        offered = without_default_model(self.available_models(connection.id))
        live = self.offered_models(connection.id)
        login_state = self._login.get(connection.id, "")
        return ConnectionInfo(
            id=connection.id,
            label=connection.label,
            harness=connection.harness,
            harness_label=harness.label if harness is not None else connection.harness,
            # A login that failed hides the saved list: the UI shows how to sign in again instead.
            models=[] if login_state else models,
            available_models=[] if login_state else offered,
            offered_models=None if login_state else list(live) if live is not None else None,
            available=available,
            reason=reason,
            capabilities=capabilities_of(
                self._known(connection.id),
                pick_profile(harness.profile if harness else None),
                isolated=is_isolated(connection),
            ),
            harness_verified=harness.verified if harness is not None else False,
            harness_installed=not missing,
            docs_url=harness.docs if harness is not None else None,
            efforts=(
                {} if login_state else info_efforts(connection, self._probed_efforts(connection))
            ),
            endpoint=connection.endpoint,
            executable=connection.executable,
            config_dir=connection.config_dir,
            secret_source=secret_source(connection),
            secret_command=secret_command(connection),
            default_model=connection.default_model,
            default_effort=connection.default_effort,
            model_labels={} if login_state else self.model_labels(connection.id),
            model_sections={} if login_state else self.model_sections(connection.id),
            models_stale=self.models_stale(connection.id),
            login_state=login_state,
            login_hint=harness.login_hint if harness is not None else "",
            commands=[] if login_state else self.commands(connection.id),
        )

    def commands(self, connection_id: str) -> builtins.list[AgentCommand]:
        """The agent's own slash commands from its last probe; [] when never asked."""
        facts = self._known(connection_id)
        connection = self._connections.get(connection_id)
        if facts is None or connection is None or connection.endpoint:
            return []
        return list(facts.commands)

    def secret_value(self, connection_id: str) -> str:
        """The key of a connection, read by a *short-lived* process only.

        The callers are ``chassis key-helper`` (a keyring connection's apiKeyHelper) and nothing in
        the server: the model listing, the connection test and the balance run in a probe child,
        which resolves the key itself. A command connection has no value here at all.
        """
        connection = self.get(connection_id)
        kind = secret_source(connection)
        if kind == "keyring":
            from . import keyring_store

            value = keyring_store.get(connection.id)
            if not value:
                raise ConnectionUnavailable(f"no key for {connection.label} in the system keyring")
        elif kind == "command":
            raise ConnectionUnavailable(
                "this connection takes its key from your own command: only Claude Code runs it"
            )
        else:
            raise ConnectionUnavailable(f"{connection.label} has no key configured")
        return value

    def api_key_helper(self, connection: Connection) -> str | None:
        """The ``apiKeyHelper`` command of a session on *connection*.

        Claude Code runs it through the shell and sends what it prints as the credential, so the
        per-session settings file never holds the key. A keyring connection gets the chassis helper
        (its own short-lived process); a command connection gets the user's command, untouched.
        """
        kind = secret_source(connection)
        if kind == "keyring":
            return key_helper_command(connection.id)
        if kind == "command":
            return secret_command(connection)
        return None

    def runtime(self, connection: Connection) -> ConnectionRuntime:
        """The environment at spawn time (a key is resolved by its keyring or command)."""
        return ConnectionRuntime(env=dict(connection.env), secrets=())
