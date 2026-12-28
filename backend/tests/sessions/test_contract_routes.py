"""Every route of the real apps is in the contract: a router missing from contract.build_app()
would drop out of contract/openapi.json without any other test noticing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from chassis.connections.catalog import ConnectionCatalog
from chassis.contract import openapi_document
from chassis.core.config import AppSettings
from chassis.projects.hub import Hub
from chassis.projects.repository import ProjectRegistry
from chassis.server import create_server_app
from chassis.usage.service import UsageService

#: Routes the real apps serve under /docs but that the contract leaves out on purpose.
#: (WebSockets and mounts are not OpenAPI operations, so they are not in either set.)
EXCLUDED: set[tuple[str, str]] = set()


def operations(document: dict[str, Any]) -> set[tuple[str, str]]:
    verbs = {"get", "post", "put", "patch", "delete"}
    return {
        (verb, path) for path, item in document["paths"].items() for verb in item if verb in verbs
    }


def test_the_contract_lists_every_route_of_the_real_apps(
    client: TestClient, tmp_path: Path
) -> None:
    settings = AppSettings(port=1, claude_dir=tmp_path / "claude")
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    usage = UsageService(
        catalog,
        statusline_file=settings.statusline_file,
        store_file=settings.state_dir / "usage.json",
    )
    hub = Hub(settings, ProjectRegistry(settings.config_dir / "projects.toml"), catalog, usage)
    server = create_server_app(settings, hub)

    # The project app (create_app, what the client fixture wraps) serves its routes under
    # /api/p/<id>/ inside the server; the contract documents them without the prefix.
    real = operations(client.app.openapi()) | operations(server.openapi())
    contract = operations(openapi_document())
    assert real - EXCLUDED == contract - EXCLUDED, (
        f"in the apps, not in the contract: {sorted(real - contract)}; "
        f"in the contract, not in the apps: {sorted(contract - real)} "
        "(add the router to chassis/contract.py build_app)"
    )
