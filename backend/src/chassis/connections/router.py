"""Connections through a wizard: what can be added, the checks, add, edit and remove."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import HTTPConnection

from ..engines.updates import HarnessUpdateError, HarnessUpdates, UnknownHarness, UpdateState
from .catalog import ConnectionInfo
from .connection import ConnectionRequestError
from .schemas import (
    ConnectionCheckRequest,
    ConnectionCheckResult,
    ConnectionCreateRequest,
    HarnessInfo,
    HarnessUpdate,
    KeyringStatus,
    ModelsRequest,
    ModelsResult,
    PresetInfo,
    SecretStatus,
    SecretUpdate,
    TestConnectionRequest,
    TestConnectionResult,
)
from .service import ConnectionService
from .wizard import harness_rows, preset_rows

router = APIRouter()


def connection_service(conn: HTTPConnection) -> ConnectionService:
    return cast(ConnectionService, conn.app.state.connection_service)


Connections = Annotated[ConnectionService, Depends(connection_service)]


@contextmanager
def connection_errors() -> Iterator[None]:
    try:
        yield
    except ConnectionRequestError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from None


@router.get("/api/connections", response_model=list[ConnectionInfo])
def list_configured(connections: Connections) -> list[ConnectionInfo]:
    return connections.catalog.list()


@router.get("/api/harnesses", response_model=list[HarnessInfo])
def harnesses(connections: Connections) -> list[HarnessInfo]:
    return harness_rows(connections.catalog)


def harness_updates(conn: HTTPConnection) -> HarnessUpdates:
    return cast(HarnessUpdates, conn.app.state.harness_updates)


Updates = Annotated[HarnessUpdates, Depends(harness_updates)]


def update_body(row: UpdateState) -> HarnessUpdate:
    """One engine update state as the endpoint's body."""
    return HarnessUpdate(
        harness=row.harness,
        label=row.label,
        installed=row.installed,
        latest=row.latest,
        available=row.available,
        method=row.method,
        command=list(row.command),
        checked_at=row.checked_at,
        status=row.status,
        exit_code=row.exit_code,
        log_path=row.log_path,
    )


@router.get("/api/harnesses/updates", response_model=list[HarnessUpdate])
def harness_update_results(updates: Updates) -> list[HarnessUpdate]:
    """The last update check of every agent CLI installed here."""
    return [update_body(row) for row in updates.results()]


@router.post("/api/harnesses/{harness_id}/update", response_model=HarnessUpdate)
def update_harness(harness_id: str, updates: Updates) -> HarnessUpdate:
    """Run the CLI's updater in the background; the answer says it is running."""
    try:
        return update_body(updates.start_update(harness_id))
    except UnknownHarness:
        raise HTTPException(status_code=404, detail=f"unknown harness: {harness_id}") from None
    except HarnessUpdateError as exc:
        raise HTTPException(
            status_code=409 if exc.code == "update_running" else 400,
            detail={"code": exc.code, "params": exc.params, "message": exc.code},
        ) from None


@router.get("/api/connections/presets", response_model=list[PresetInfo])
def presets() -> list[PresetInfo]:
    return preset_rows()


@router.get("/api/connections/keyring", response_model=KeyringStatus)
def keyring(connections: Connections) -> KeyringStatus:
    return connections.keyring()


@router.post("/api/connections/check", response_model=ConnectionCheckResult)
async def check(body: ConnectionCheckRequest, connections: Connections) -> ConnectionCheckResult:
    with connection_errors():
        return await connections.check(body.id)


@router.post("/api/connections/models", response_model=ModelsResult)
def models(body: ModelsRequest, connections: Connections) -> ModelsResult:
    with connection_errors():
        return connections.models(body)


@router.post("/api/connections/test-connection", response_model=TestConnectionResult)
def test_connection(body: TestConnectionRequest, connections: Connections) -> TestConnectionResult:
    with connection_errors():
        return connections.test_connection(body)


@router.get("/api/connections/{connection_id}/secret-status", response_model=SecretStatus)
def secret_status(connection_id: str, connections: Connections) -> SecretStatus:
    with connection_errors():
        return connections.secret_status(connection_id)


@router.post("/api/connections/{connection_id}/refresh-models", response_model=ConnectionInfo)
def refresh_models(connection_id: str, connections: Connections) -> ConnectionInfo:
    """Sync handler: FastAPI runs it in a worker thread, off the event loop."""
    with connection_errors():
        return connections.refresh_models(connection_id)


@router.post("/api/connections", response_model=ConnectionInfo)
async def save(body: ConnectionCreateRequest, connections: Connections) -> ConnectionInfo:
    with connection_errors():
        return await connections.save(body)


@router.post("/api/connections/{connection_id}/secret", response_model=ConnectionInfo)
def set_secret(connection_id: str, body: SecretUpdate, connections: Connections) -> ConnectionInfo:
    with connection_errors():
        return connections.set_secret(connection_id, body)


@router.delete("/api/connections/{connection_id}")
def remove(connection_id: str, connections: Connections) -> dict[str, Any]:
    with connection_errors():
        return connections.remove(connection_id)
