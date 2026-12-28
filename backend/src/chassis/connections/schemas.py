"""Request and answer bodies of the connection endpoints."""

from __future__ import annotations

from pydantic import BaseModel


class ConnectionCheckRequest(BaseModel):
    id: str


class ConnectionCheckResult(BaseModel):
    id: str
    ok: bool
    #: One plain sentence for the user; ``details`` carries the technical text behind it.
    error: str | None = None
    details: str | None = None
    label: str
    harness: str
    models: list[str] = []
    #: Display names by model id (the names Claude Code's ``/model`` shows); empty = show the id.
    model_labels: dict[str, str] = {}
    installed: bool = True
    verified: bool = False
    docs_url: str | None = None
    via: str | None = None


class HarnessInfo(BaseModel):
    """One row of step 1: a harness chassis can start, installed or not."""

    id: str
    label: str
    installed: bool
    #: The ``requires`` that are not on PATH.
    missing: list[str] = []
    verified: bool = False
    docs: str | None = None
    via: str | None = None
    supports_endpoint: bool = False
    #: The command the user runs to sign in.
    login_hint: str = ""
    #: The connections of this harness that are offered in Settings.
    configured: list[str] = []
    #: The agent's own login: ``ok``, ``signed_out``, ``expired`` or ``unknown`` (not ok).
    #: Step 2 of the onboarding connects an agent that is signed in by itself.
    login_state: str = "unknown"
    #: When the login stops working, if the agent says (Claude does).
    login_expires: str | None = None
    #: What the login is, never the account itself: ``account``, ``api_key``,
    #: ``providers`` or ``console`` (an OpenCode Console login to renew).
    login_kind: str = ""
    #: The plan ("claude.ai · Pro", "ChatGPT") or the provider names ("OpenCode Go · …").
    login_detail: str | None = None


class HarnessUpdate(BaseModel):
    """Whether one agent CLI has an update, and the state of its update run."""

    harness: str
    label: str
    #: The versions found: the CLI's own and the registry's; null when one could not be read.
    installed: str | None = None
    latest: str | None = None
    #: ``latest`` is newer than ``installed``.
    available: bool = False
    #: How the CLI is installed: ``npm``, ``brew``, ``native`` or ``unknown`` (no button).
    method: str = "unknown"
    #: The command that updates it, as an argument list.
    command: list[str] = []
    checked_at: str | None = None
    #: The update run: ``idle``, ``running``, ``done`` or ``failed``.
    status: str = "idle"
    exit_code: int | None = None
    log_path: str | None = None


class SecretRef(BaseModel):
    """Where a key lives: the OS keyring, or a command the user wrote.

    ``env_name`` is the variable the user chose: with no pasted key, chassis stores
    the command that prints it from the user's login shell itself.
    """

    keyring: str | None = None
    command: str | None = None
    env_name: str | None = None


class KeyringStatus(BaseModel):
    available: bool
    #: ``module_missing``, ``no_backend``, ``insecure_backend`` or ``unreachable``.
    kind: str | None = None
    reason: str | None = None


class ModelsRequest(BaseModel):
    base_url: str
    #: The key the user just pasted: it goes to the probe child on stdin and is never kept here.
    key: str | None = None
    secret: SecretRef | None = None
    #: An existing connection: its own reference comes from ``connections.toml`` in the child.
    connection: str | None = None


class ModelsResult(BaseModel):
    ok: bool
    #: Empty when the server does not list its models (then the user types them).
    models: list[str] = []
    #: Whether the endpoint answered a model list at all.
    listing: bool = False
    #: A code the UI translates (``key_refused``, ``unreachable``, ``command_empty``, …).
    case: str | None = None
    #: The raw text behind the code, shown only under "Dettagli".
    details: str | None = None
    status: int | None = None


class TestConnectionRequest(BaseModel):
    base_url: str
    #: The model to ask for; empty when none is known yet, and then only the model list is asked.
    model: str = ""
    key: str | None = None
    secret: SecretRef | None = None
    connection: str | None = None


class SecretStatus(BaseModel):
    """Whether the key of a connection can be resolved right now; never a value."""

    ok: bool
    #: A code the UI translates (``no_key``, ``command_empty``, ``module_missing``, …).
    case: str | None = None
    #: The raw text, behind "Dettagli" only.
    details: str | None = None


class PresetEndpointInfo(BaseModel):
    id: str
    label: str
    url: str


class PresetInfo(BaseModel):
    """One known provider (a vendor): its addresses and the variable its key can come from."""

    id: str
    label: str
    #: The well-known variable a key may live in; ``env_found`` is only yes/no.
    env: str
    env_found: bool
    docs: str
    endpoints: list[PresetEndpointInfo]


CONNECTION_CASES = (
    "ok",
    "key_refused",
    "wrong_address",
    "unknown_model",
    "unreachable",
    "failed",
    "no_model",
    "redirected",
)


class TestConnectionResult(BaseModel):
    ok: bool
    status: int | None = None
    error: str | None = None
    #: One of ``CONNECTION_CASES``; the sentence itself is built by the UI in the user's language.
    case: str | None = None
    #: The English sentence, for logs and for callers that do not know ``case``.
    reason: str | None = None
    details: str | None = None


class ConnectionCreateRequest(BaseModel):
    id: str | None = None
    label: str | None = None
    harness: str | None = None
    models: list[str] | None = None
    executable: str | None = None
    args: list[str] | None = None
    config_dir: str | None = None
    #: Claude Code only: another API server.
    endpoint: str | None = None
    secret: SecretRef | None = None
    #: The key to store in the keyring (the user pasted it; never returned, never logged).
    key: str | None = None
    #: True when the wizard adds a connection: an id that already exists is refused.
    new_connection: bool = False
    #: The default for a new session; ``None`` keeps what is stored, ``""`` clears it.
    default_model: str | None = None
    default_effort: str | None = None


class SecretUpdate(BaseModel):
    secret: SecretRef
    key: str | None = None
