"""What the wizard offers: the harnesses, the known presets and the harness check."""

from __future__ import annotations

import asyncio
import os

from ..engines.acp_common import AcpStartError
from ..engines.adapters import ensure_adapter, installed_bin
from ..engines.auth_errors import login_expired_line
from ..engines.harnesses import Harness
from .catalog import ConnectionCatalog
from .connection import Connection, UnknownConnection
from .login import Login, login_of
from .presets import PRESETS
from .schemas import ConnectionCheckResult, HarnessInfo, PresetEndpointInfo, PresetInfo


def harness_rows(catalog: ConnectionCatalog) -> list[HarnessInfo]:
    """Every harness of the table, with what is missing for it and the connections it has."""
    harnesses = catalog.harness_table().list()
    # One offline status command per agent, before the connections are read: a login that came
    # back asks for the models again, instead of leaving the old failure's hidden list in place.
    logins = {harness.id: login_of(harness) for harness in harnesses}
    _models_after_login_change(catalog, harnesses, logins)
    by_harness: dict[str, list[str]] = {}
    failed: dict[str, str] = {}
    for info in catalog.list():
        by_harness.setdefault(info.harness, []).append(info.id)
        if info.login_state:
            failed[info.harness] = info.login_state
    rows: list[HarnessInfo] = []
    for harness in harnesses:
        # A listing that failed for the login is newer than the offline status command.
        login = Login(failed[harness.id]) if harness.id in failed else logins[harness.id]
        missing = harness.missing()
        own = by_harness.get(harness.id, [])
        rows.append(
            HarnessInfo(
                id=harness.id,
                label=harness.label,
                installed=not missing,
                missing=missing,
                verified=harness.verified,
                docs=harness.docs,
                via=harness.via,
                supports_endpoint=harness.supports_endpoint,
                login_hint=harness.login_hint,
                configured=own,
                login_state=login.state,
                login_expires=login.expires_at,
                login_kind=login.kind,
                login_detail=login.detail,
            )
        )
    return rows


def _models_after_login_change(
    catalog: ConnectionCatalog, harnesses: list[Harness], logins: dict[str, Login]
) -> None:
    """Probe again the models of an agent whose login just changed for the better.

    The "check again" of the Agents step and of Settings goes through here. Two signs matter: a
    listing that failed for the login and no longer does, and the offline status command going
    from not ``ok`` to ``ok``. The second is the only one Claude Code gives (it lists its models
    while signed out, so its probe never fails), and both ask for the list once more instead of
    leaving the old answer in place. A spinner covers the wait.
    """
    for harness in harnesses:
        login = logins[harness.id]
        came_back = catalog.login_came_back(harness.id, login.state)
        own = [
            connection.id
            for connection in catalog.connections()
            if connection.harness == harness.id and catalog.is_configured(connection)
        ]
        if came_back:
            again = own
        else:
            again = [
                connection_id
                for connection_id in own
                if catalog.login_state(connection_id) not in (None, login.state)
            ]
        for connection_id in again:
            catalog.forget_discovery(connection_id)
            catalog.refresh_models(connection_id)


def preset_rows() -> list[PresetInfo]:
    """The providers chassis already knows: one table, no models, no keys."""
    return [
        PresetInfo(
            id=preset.id,
            label=preset.label,
            env=preset.env,
            # Whether the variable exists here is a yes/no: its value never leaves the child.
            env_found=bool(os.environ.get(preset.env)),
            docs=preset.docs,
            endpoints=[
                PresetEndpointInfo(id=endpoint.id, label=endpoint.label, url=endpoint.url)
                for endpoint in preset.endpoints
            ],
        )
        for preset in PRESETS
    ]


def is_known(catalog: ConnectionCatalog, connection_id: str) -> bool:
    try:
        catalog.get(connection_id)
    except UnknownConnection:
        return False
    return True


def is_configured(catalog: ConnectionCatalog, connection_id: str) -> bool:
    """Whether the connection is offered today; one left `enabled = false` can be added again."""
    return connection_id in {info.id for info in catalog.list()}


def connection_for(catalog: ConnectionCatalog, harness: Harness) -> Connection:
    """The connection of a harness checked from the wizard, or a temporary default one."""
    if is_known(catalog, harness.id):
        return catalog.get(harness.id)
    return Connection(id=harness.id, label=harness.label, harness=harness.id)


async def check_harness(catalog: ConnectionCatalog, harness: Harness) -> ConnectionCheckResult:
    """Check that the harness answers, with one plain sentence and the technical text behind it."""
    connection = connection_for(catalog, harness)
    command = connection.executable or harness.command
    missing = catalog.missing(connection, harness)
    if missing:
        return ConnectionCheckResult(
            id=harness.id,
            ok=False,
            error=f"{harness.label} is not installed",
            details=f"{', '.join(missing)} not found on PATH.\nDocs: {harness.docs}",
            label=harness.label,
            harness=harness.id,
            installed=False,
            verified=harness.verified,
            docs_url=harness.docs,
            via=harness.via,
        )
    if harness.package and installed_bin(harness) is None:
        # The adapter is installed here, once, so a new connection does not wait for a session.
        try:
            await ensure_adapter(harness)
        except AcpStartError as exc:
            return ConnectionCheckResult(
                id=harness.id,
                ok=False,
                error=f"The {harness.label} adapter could not be installed",
                details=f"{exc}\nDocs: {harness.docs}",
                label=harness.label,
                harness=harness.id,
                installed=True,
                verified=harness.verified,
                docs_url=harness.docs,
                via=harness.via,
            )
    # The check asks the agent again: a cached answer is not a verdict.
    catalog.forget_discovery(connection.id)
    facts = await asyncio.to_thread(catalog.discover, connection)
    if facts is not None:
        models = [model for model, _ in facts.models]
        return ConnectionCheckResult(
            id=harness.id,
            ok=True,
            label=harness.label,
            harness=harness.id,
            models=models,
            model_labels={model: label for model, label in facts.models if label != model},
            installed=True,
            verified=harness.verified,
            docs_url=harness.docs,
            via=harness.via,
        )
    login_state = catalog.login_state(connection.id)
    if login_state is not None:
        return ConnectionCheckResult(
            id=harness.id,
            ok=False,
            error=login_expired_line(harness.id, catalog.login_error(connection.id))
            or f"{harness.label} login expired",
            label=harness.label,
            harness=harness.id,
            installed=True,
            verified=harness.verified,
            docs_url=harness.docs,
            via=harness.via,
        )
    return ConnectionCheckResult(
        id=harness.id,
        ok=False,
        error=f"{harness.label} does not answer",
        details=(
            f"`{command}` did not answer a start-up check. Open {harness.label} once from a "
            f"terminal (run `{harness.login_hint or command}`) and try again.\nDocs: {harness.docs}"
        ),
        label=harness.label,
        harness=harness.id,
        installed=True,
        verified=harness.verified,
        docs_url=harness.docs,
        via=harness.via,
    )
