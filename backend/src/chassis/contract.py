"""The written API contract: the OpenAPI document and the event schema.

``contract/openapi.json``, ``contract/events.schema.json`` and ``contract/VERSION`` at the repo
root are generated from here by ``scripts/export_contract.py``; a test fails when they drift.
The OpenAPI document lists the server routes and the routes of one project, both without the
``/p/<id>`` prefix (a project route is served at ``/api/p/<id>/...`` by the server).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from .appearance import create_settings_router
from .appsettings.logins import router as logins_router
from .appsettings.router import router as appsettings_router
from .attachments.router import router as attachments_router
from .channels.router import router as channels_router
from .connections.router import router as connections_router
from .core.config import Settings
from .core.contract_version import CONTRACT_VERSION
from .events.router import router as events_router
from .files.router import router as files_router
from .gather.router import router as gather_router
from .memory.backup_router import router as memory_backup_router
from .memory.router import router as memory_router
from .memory.user_router import router as user_memory_router
from .project_router import create_project_router
from .projects.router import router as projects_router
from .runs.router import router as runs_router
from .runs.schemas import ChassisEvent
from .sessions.router import router as sessions_router
from .usage.router import create_usage_router

#: The ACP schema the tests validate the payloads against (``tests/fixtures/acp/README.md``).
ACP_COMMENT = (
    "Open object: an ACP v1 payload exactly as the protocol defines it (camelCase keys); "
    "chassis tests validate it against agentclientprotocol schema/v1 at commit d971c3ae0fbf."
)
_ACP_PAYLOADS = ("update", "permission", "turn", "init")


def build_app() -> FastAPI:
    """An app with every route, wired to nothing: enough to describe them, never to serve them."""
    app = FastAPI(title="chassis", version=str(CONTRACT_VERSION))
    for router in (
        appsettings_router,
        logins_router,
        user_memory_router,
        memory_backup_router,
        projects_router,
        events_router,
    ):
        app.include_router(router)
    placeholder = cast(Any, None)  # the routers read their service only when a request arrives
    only_config_dir = cast(Settings, SimpleNamespace(app=SimpleNamespace(config_dir=Path())))
    app.include_router(create_project_router(only_config_dir))
    for router in (runs_router, connections_router, channels_router, sessions_router):
        app.include_router(router)
    app.include_router(attachments_router)
    app.include_router(create_usage_router(placeholder))
    app.include_router(create_settings_router(placeholder))
    app.include_router(files_router)
    app.include_router(memory_router)
    app.include_router(gather_router)
    return app


def openapi_document() -> dict[str, Any]:
    app = build_app()
    return get_openapi(title=app.title, version=app.version, routes=app.routes)


def events_schema() -> dict[str, Any]:
    schema = ChassisEvent.model_json_schema()
    for name in _ACP_PAYLOADS:
        prop = schema["properties"][name]
        # The payload is `dict | None`; the comment goes on the property itself.
        prop["$comment"] = ACP_COMMENT
    return schema


def dump(document: dict[str, Any]) -> str:
    """The committed form: sorted keys, 2-space indent, trailing newline."""
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def expected_files() -> dict[str, str]:
    """File name inside ``contract/`` -> its exact content."""
    return {
        "openapi.json": dump(openapi_document()),
        "events.schema.json": dump(events_schema()),
        "VERSION": f"{CONTRACT_VERSION}\n",
    }
