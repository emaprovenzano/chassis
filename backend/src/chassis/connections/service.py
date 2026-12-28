"""What the connection endpoints do: check, list models, test a connection, save, set a key, remove.

Only *configured* connections are listed (``ConnectionCatalog.list``); this is how a connection
becomes configured. Writing goes through ``repository``, which replaces a single
``[connections.<id>]`` table and leaves the rest of the user's file alone.

Two shapes:

- a connection of **any harness**: ``harness``, the models the user checked after the harness's own
  check, and optionally an ``executable`` and a ``config_dir``;
- a **Claude Code connection to another server** (DeepSeek, GLM, MiMo, Kimi, any
  Claude-compatible server): ``endpoint`` is its base URL, and the key lives in the OS keyring or
  in a command the user wrote, referenced by ``secret = { keyring = ... }`` or
  ``secret = { command = ... }``. The value is never written to a file, never returned by an API
  and never logged; a request may only *carry* it (the user pastes it in the wizard).

Only Claude Code takes a key or an endpoint for now: any other harness refuses them.

A file that still holds the old ``secrets = { ... }`` table loads: the table is ignored and the
connection is not configured.

Every request that needs a key goes through the probe child (``chassis provider-probe``): this
process never resolves one.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from typing import Any

from ..core import logs
from ..engines.auth_errors import login_expired_line
from ..engines.harnesses import Harness
from ..engines.profiles.claude import HARNESS_ID
from . import keyring_store
from .catalog import ConnectionCatalog, ConnectionInfo
from .connection import (
    Connection,
    ConnectionRequestError,
    UnknownConnection,
    shell_command_for_variable,
)
from .keys import ProbeChild, key_status, secret_payload
from .probe import run_probe
from .repository import ConnectionFileError, check_id, set_enabled, write_connection
from .schemas import (
    ConnectionCheckResult,
    ConnectionCreateRequest,
    KeyringStatus,
    ModelsRequest,
    ModelsResult,
    SecretRef,
    SecretStatus,
    SecretUpdate,
    TestConnectionRequest,
    TestConnectionResult,
)
from .wizard import check_harness, is_configured, is_known

log = logs.get("connections")

SLUG = re.compile(r"[^a-z0-9]+")
SLUG_MAX = 32
#: A command the user wrote is one line, and not a script dump.
COMMAND_MAX = 1_000
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
VAR_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def validate_base_url(url: str | None) -> str | None:
    """Why *url* is not an acceptable endpoint, or ``None``."""
    if not url or not url.strip():
        return "a base URL is required"
    value = url.strip()
    if any(char in value for char in " \t\r\n"):
        return "the base URL contains a space"
    host_part = value.split("://", 1)[-1].split("/", 1)[0]
    if "@" in host_part:
        return "the base URL must not carry credentials"
    lowered = value.lower()
    if lowered.startswith("https://"):
        host = value[len("https://") :].split("/", 1)[0].split(":", 1)[0]
        return None if host else "the base URL has no host"
    if lowered.startswith("http://"):
        host = value[len("http://") :].split("/", 1)[0].split(":", 1)[0]
        return None if host in LOCAL_HOSTS else "use https (http is allowed only for localhost)"
    return "the base URL must start with https:// (or http://127.0.0.1)"


def slug_for(label: str) -> str:
    """A connection id from a label: lowercase, dashes, at most 32 characters."""
    slug = SLUG.sub("-", (label or "").lower()).strip("-")
    slug = slug[:SLUG_MAX].rstrip("-")
    return slug or "endpoint"


def _checked_url(url: str | None) -> None:
    problem = validate_base_url(url)
    if problem is not None:
        raise ConnectionRequestError(400, problem)


def _host_of(url: str | None) -> str | None:
    if not url:
        return None
    return url.split("://", 1)[-1].split("/", 1)[0]


def _clean(models: list[str] | None) -> list[str]:
    return sorted(dict.fromkeys(model for model in models or [] if model))


class ConnectionService:
    """The connection endpoints bound to one catalog."""

    def __init__(
        self,
        catalog: ConnectionCatalog,
        *,
        child: ProbeChild | None = None,
    ) -> None:
        self.catalog = catalog
        self.run_child: ProbeChild = child or run_probe

    # -- reading ---------------------------------------------------------

    def harness(self, harness_id: str) -> Harness | None:
        return self.catalog.harness_table().find(harness_id)

    def keyring(self) -> KeyringStatus:
        state = keyring_store.available()
        return KeyringStatus(available=state.available, kind=state.kind, reason=state.reason)

    async def check(self, harness_id: str) -> ConnectionCheckResult:
        harness = self.harness(harness_id)
        if harness is None:
            raise ConnectionRequestError(404, f"unknown harness: {harness_id}")
        return await check_harness(self.catalog, harness)

    def models(self, body: ModelsRequest) -> ModelsResult:
        """The models an endpoint lists, read in the probe child .

        Two URLs are tried there: ``<base>/v1/models`` and, on 404, ``<scheme>://<host>/v1/models``.
        The key never enters this process: a pasted one goes to the child on stdin, a saved one is
        resolved by the child from its reference.
        """
        _checked_url(body.base_url)
        result = self.run_child(
            "models",
            {
                "base_url": body.base_url.strip(),
                "secret": secret_payload(body.secret),
                "key": body.key or None,
                "connection": body.connection or None,
            },
        )
        logs.event(
            "connections",
            "connection.models",
            level=logs.AI_SUPP,
            host=_host_of(body.base_url),
            status=result.get("status"),
            ok="yes" if result.get("ok") else "no",
        )
        return ModelsResult(
            ok=bool(result.get("ok")),
            listing=bool(result.get("listing")),
            models=[str(item) for item in result.get("models") or [] if item],
            case=result.get("case"),
            details=result.get("details"),
            status=result.get("status"),
        )

    def test_connection(self, body: TestConnectionRequest) -> TestConnectionResult:
        """One ``max_tokens: 1`` request to ``<base>/v1/messages``, run in the probe child.

        The test needs a model the user already checked . A 404 whose error names the
        model is an unknown model; any other 404 is a wrong address.
        """
        _checked_url(body.base_url)
        result = self.run_child(
            "test",
            {
                "base_url": body.base_url.strip(),
                "model": body.model.strip(),
                "secret": secret_payload(body.secret),
                "key": body.key or None,
                "connection": body.connection or None,
            },
        )
        logs.event(
            "connections",
            "connection.test_connection",
            level=logs.AI_SUPP,
            host=_host_of(body.base_url),
            model=body.model,
            status=result.get("status"),
            ok="yes" if result.get("ok") else "no",
        )
        return TestConnectionResult(
            ok=bool(result.get("ok")),
            status=result.get("status"),
            case=result.get("case"),
            details=result.get("details"),
        )

    def secret_status(self, connection_id: str) -> SecretStatus:
        """Whether the key can be resolved now (keyring entry there, command prints something)."""
        return SecretStatus(**key_status(self.run_child, self._connection(connection_id)))

    def refresh_models(self, connection_id: str) -> ConnectionInfo:
        """Ask the agent for its models now (blocking); a failure keeps the last good list."""
        connection = self._connection(connection_id)
        self.catalog.forget_discovery(connection_id)  # the cache would answer within its TTL
        if not self.catalog.refresh_models(connection_id):
            state = self.catalog.login_state(connection_id)
            if state is not None:
                line = login_expired_line(
                    connection.harness, self.catalog.login_error(connection_id)
                )
                raise ConnectionRequestError(502, line or "The agent's login expired.")
            raise ConnectionRequestError(
                502, "The agent did not answer: the previous model list is kept."
            )
        return self.catalog.info(connection)

    def _connection(self, connection_id: str) -> Connection:
        try:
            return self.catalog.get(connection_id)
        except UnknownConnection:
            raise ConnectionRequestError(404, f"unknown connection: {connection_id}") from None

    # -- writing ---------------------------------------------------------

    async def save(self, body: ConnectionCreateRequest) -> ConnectionInfo:
        catalog = self.catalog
        connection_id = check_id(body.id or slug_for(body.label or ""))
        if body.new_connection and is_configured(catalog, connection_id):
            raise ConnectionRequestError(
                400, f"a connection with id {connection_id!r} already exists"
            )
        existing = catalog.get(connection_id) if is_known(catalog, connection_id) else None
        harness = self._harness_of(body, existing)
        _check_supported(body, harness)
        values = await self._values(body, connection_id, existing, harness)
        for key in ("default_model", "default_effort"):
            if getattr(body, key) is not None:
                values[key] = getattr(body, key).strip()
        _drop_orphan_default(values, existing)
        values["enabled"] = True
        await self._add_efforts(connection_id, harness, values, existing)
        logs.event(
            "connections",
            "connection.save",
            connection=connection_id,
            harness=values.get("harness"),
            models=len(values.get("models") or []),
            efforts=len(values.get("efforts") or {}),
            endpoint_host=_host_of(values.get("endpoint")),
            secret_kind=next(iter(values.get("secret") or {}), None),
        )
        self._write(connection_id, values)
        try:
            return catalog.info(catalog.get(connection_id))
        except UnknownConnection:  # pragma: no cover - just written
            raise ConnectionRequestError(500, "connection vanished after save") from None

    def _harness_of(self, body: ConnectionCreateRequest, existing: Connection | None) -> Harness:
        harness_id = body.harness or (existing.harness if existing is not None else HARNESS_ID)
        harness = self.harness(harness_id)
        if harness is None:
            raise ConnectionRequestError(400, f"unknown harness: {harness_id}")
        return harness

    async def _values(
        self,
        body: ConnectionCreateRequest,
        connection_id: str,
        existing: Connection | None,
        harness: Harness,
    ) -> dict[str, Any]:
        """The table to write, by what is being saved."""
        values: dict[str, Any] = {"harness": harness.id}
        for key in ("executable", "config_dir"):
            if getattr(body, key) is not None:
                values[key] = getattr(body, key).strip()
        if body.args is not None:
            values["args"] = body.args
        if harness.id != HARNESS_ID:
            values.update(self._harness_values(body, harness, connection_id, existing))
        elif existing is not None and body.endpoint is not None and not body.new_connection:
            values.update(self._other_endpoint_values(body, existing))
        elif existing is not None and body.endpoint is None:
            values.update(self._edited_values(body, existing))
        else:
            _claude_values(body, values)
        return values

    def _harness_values(
        self,
        body: ConnectionCreateRequest,
        harness: Harness,
        connection_id: str,
        existing: Connection | None,
    ) -> dict[str, Any]:
        models = (
            body.models if body.models is not None else list(self.catalog.models(connection_id))
        )
        found: dict[str, Any] = {
            "label": body.label or (existing.label if existing is not None else harness.label),
            "models": _clean(models),
        }
        return found

    @staticmethod
    def _other_endpoint_values(
        body: ConnectionCreateRequest, existing: Connection
    ) -> dict[str, Any]:
        """Another endpoint of the same connection (MiMo's clusters): only the endpoint moves;
        the key reference and the models stay."""
        _checked_url(body.endpoint)
        values: dict[str, Any] = {
            "label": body.label or existing.label,
            "endpoint": (body.endpoint or "").strip(),
        }
        if body.models is not None:
            values["models"] = _clean(body.models)
        return values

    @staticmethod
    def _edited_values(body: ConnectionCreateRequest, existing: Connection) -> dict[str, Any]:
        """An existing connection edited from its own modal: the models here, the colour elsewhere.

        Nothing about its harness, endpoint or key changes. Claude Code on its account is
        re-added the same way, after a removal.
        """
        values: dict[str, Any] = {"label": body.label or existing.label}
        if body.models is not None:
            models = _clean(body.models)
            if not models:
                raise ConnectionRequestError(400, "at least one model is required")
            values["models"] = models
        return values

    async def _add_efforts(
        self,
        connection_id: str,
        harness: Harness,
        values: dict[str, Any],
        existing: Connection | None,
    ) -> None:
        """The effort levels the agent advertises for the checked models, read by one probe.

        Only the models whose levels are not known yet are asked for: a probe starts the agent,
        and saving an unchanged connection must not pay for that again.
        """
        selected = [model for model in values.get("models") or [] if model]
        known = dict(existing.efforts) if existing is not None else {}
        efforts = {model: known[model] for model in selected if model in known}
        pending = tuple(model for model in selected if model not in known)
        if pending:
            base = existing or Connection(id=connection_id, label=connection_id, harness=harness.id)
            target = replace(
                base,
                harness=harness.id,
                executable=values.get("executable", base.executable) or None,
                args=tuple(values.get("args", base.args)),
                config_dir=values.get("config_dir", base.config_dir) or None,
                endpoint=values.get("endpoint", base.endpoint) or None,
            )
            self.catalog.forget_discovery(connection_id)
            # The probe starts the agent: off the event loop, or the whole server waits.
            facts = await asyncio.to_thread(self.catalog.discover, target, pending)
            if facts is not None:  # a model it gave no levels is known too: no probe next save
                efforts.update({m: facts.efforts.get(m, ()) for m in pending})
        if efforts:
            values["efforts"] = {model: list(levels) for model, levels in efforts.items()}

    def _write(self, connection_id: str, values: dict[str, Any]) -> None:
        try:
            write_connection(self.catalog.connections_file, connection_id, values)
        except (ConnectionFileError, OSError) as exc:
            raise ConnectionRequestError(400, str(exc)) from None
        self.catalog.refresh()

    def set_secret(self, connection_id: str, body: SecretUpdate) -> ConnectionInfo:
        """Point an existing connection at a new key (the keyring value, a variable name)."""
        connection = self._connection(connection_id)
        values: dict[str, Any] = {}
        _store_secret(connection, body.secret, body.key, values)
        self._write(connection_id, values)
        return self.catalog.info(self.catalog.get(connection_id))

    def remove(self, connection_id: str) -> dict[str, Any]:
        """Remove a connection: every one, the Claude subscription included.

        Removing writes ``enabled = false``; the wizard's step 1 then offers the choice again, so
        Claude Pro can be added back after a removal.
        """
        connection = self._connection(connection_id)
        deleted = False
        if connection.secret.get("keyring"):
            deleted = keyring_store.delete(connection_id)
        logs.event(
            "connections",
            "connection.remove",
            connection=connection_id,
            keyring="yes" if deleted else "no",
        )
        try:
            set_enabled(self.catalog.connections_file, connection_id, False)
        except (ConnectionFileError, OSError) as exc:
            raise ConnectionRequestError(400, str(exc)) from None
        self.catalog.refresh()
        return {"id": connection_id, "enabled": False, "keyring_deleted": deleted}


def _drop_orphan_default(values: dict[str, Any], existing: Connection | None) -> None:
    """The default model is one of the checked models: unchecking it clears it ."""
    models = values.get("models", existing.models if existing else ())
    default = values.get("default_model", existing.default_model if existing else None)
    if models and default and default not in models:
        values["default_model"] = ""
        values["default_effort"] = ""


def _check_supported(body: ConnectionCreateRequest, harness: Harness) -> None:
    """Another endpoint and a key are Claude Code's only: keys for other harnesses come later."""
    if body.endpoint and not harness.supports_endpoint:
        raise ConnectionRequestError(
            400, f"{harness.label} cannot use another API endpoint: leave the endpoint empty"
        )
    secret = body.secret
    has_secret = bool(body.key) or (
        secret is not None and bool(secret.keyring or secret.command or secret.env_name)
    )
    if has_secret and harness.id != HARNESS_ID:
        raise ConnectionRequestError(
            400, f"keys are not supported for {harness.label} yet: it signs in on its own"
        )


def _claude_values(body: ConnectionCreateRequest, values: dict[str, Any]) -> None:
    """Build the table of a new Claude Code connection from the form: on its own account, or on
    another server when an endpoint is given."""
    models = sorted({model.strip() for model in body.models or [] if model.strip()})
    endpoint = (body.endpoint or "").strip()
    values["label"] = (body.label or body.id or "endpoint").strip()
    if not endpoint:
        if models:
            values["models"] = models
        return
    _checked_url(endpoint)
    if not models:
        raise ConnectionRequestError(400, "at least one model is required")
    # No model of its own: every session pins the one it picked.
    values["endpoint"] = endpoint
    values["models"] = models
    secret_values: dict[str, Any] = {}
    _store_secret(None, body.secret or SecretRef(), body.key, secret_values)
    values.update(secret_values)


def _command_secret(secret: SecretRef) -> str:
    """The command a ``{command}`` reference stands for, or ``""``."""
    command = (secret.command or "").strip()
    if command:
        if len(command) > COMMAND_MAX:
            raise ConnectionRequestError(400, "that command is too long")
        if any(char in command for char in "\x00\r\n"):
            raise ConnectionRequestError(400, "the command must be one line")
    return command


def _store_secret(
    connection: Connection | None,
    secret: SecretRef,
    key: str | None,
    values: dict[str, Any],
) -> None:
    """Turn the wizard's choice into ``secret = {...}`` .

    Two sources only: the OS keyring (the value is written here, in the request handler, and
    dropped: no variable kept, no redactor entry, no log) or a command the user wrote (chassis
    stores the text and never runs it).
    """
    command = _command_secret(secret)
    if command:
        _forget_keyring(connection)
        values["secret"] = {"command": command}
        return
    # No pasted key and the user named a variable: chassis writes the command itself.
    # The user never types it, and the value stays where it already is: in their shell.
    variable = (secret.env_name or "").strip()
    value = (key or "").strip()
    if not value and variable:
        if not VAR_NAME.fullmatch(variable):
            raise ConnectionRequestError(400, "that is not a variable name")
        _forget_keyring(connection)
        values["secret"] = {"command": shell_command_for_variable(variable)}
        return
    # The keyring is the default: store the pasted key, keep a reference only.
    connection_id = secret.keyring or (connection.id if connection is not None else "")
    if not connection_id:
        raise ConnectionRequestError(400, "a keyring entry needs the connection id")
    _keyring_write(connection_id, value, connection)
    values["secret"] = {"keyring": connection_id}


def _keyring_write(connection_id: str, value: str, connection: Connection | None) -> None:
    state = keyring_store.available()
    if not state.available:
        raise ConnectionRequestError(
            400, f"{state.kind or 'no_backend'}: {state.reason or 'no usable keyring'}"
        )
    if not value:
        raise ConnectionRequestError(400, "paste the key first")
    _forget_keyring(connection, keep=connection_id)
    try:
        keyring_store.set(connection_id, value)
    except Exception as exc:  # noqa: BLE001 - the keyring refused the write
        raise ConnectionRequestError(400, f"the keyring refused the key: {exc}") from None


def _forget_keyring(connection: Connection | None, *, keep: str | None = None) -> None:
    """Drop the keyring entry a connection is leaving (another source, another entry)."""
    if connection is None:
        return
    old = connection.secret.get("keyring")
    if old and old != keep:
        keyring_store.delete(old)
