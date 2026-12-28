"""One warning after the first turn of a session that never listed the chassis tools."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, create_session, events, send, wait_status, wait_until

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings


@pytest.fixture()
def client(
    settings: Settings, catalog: ConnectionCatalog, fake_engine: FakeEngine
) -> Iterator[TestClient]:
    """The app builds its own manager, so the MCP endpoint is there."""
    with TestClient(
        create_app(settings, catalog=catalog, engine=fake_engine), headers=AUTH, base_url=BASE_URL
    ) as c:
        yield c


def with_tools(fake_engine: FakeEngine) -> None:
    """Make the fake agent say it accepted the HTTP MCP server."""
    start = fake_engine.start

    async def started(config):
        session = await start(config)
        session.mcp_http_used = True
        return session

    fake_engine.start = started  # type: ignore[method-assign]


def notices(client: TestClient, session_id: str) -> list[dict]:
    return [
        e
        for e in events(client, session_id)
        if (e.get("update") or {}).get("sessionUpdate") == "notice"
        and "chassis tools" in e["update"]["title"]
    ]


def test_a_session_that_never_listed_the_tools_is_warned_once(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    with_tools(fake_engine)
    session = create_session(client, connection=None, kind="reasoning")
    send(client, session["run_id"], "hello")
    wait_status(client, session["run_id"], "idle")
    found = wait_until(lambda: notices(client, session["run_id"]), message="no warning")
    assert "chassis mem" in found[0]["update"]["description"]
    send(client, session["run_id"], "again")
    wait_status(client, session["run_id"], "idle")
    assert len(notices(client, session["run_id"])) == 1


def test_a_session_that_listed_the_tools_is_not_warned(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    with_tools(fake_engine)
    session = create_session(client, connection=None, kind="reasoning")
    client.app.state.mcp.mark_listed(session["run_id"])  # type: ignore[attr-defined]
    send(client, session["run_id"], "hello")
    wait_status(client, session["run_id"], "idle")
    assert notices(client, session["run_id"]) == []


def test_a_session_without_http_tools_gets_no_second_warning(
    client: TestClient, fake_engine: FakeEngine
) -> None:
    """The engine already says tools are unavailable when it refuses HTTP MCP."""
    session = create_session(client, connection=None, kind="reasoning")
    send(client, session["run_id"], "hello")
    wait_status(client, session["run_id"], "idle")
    assert notices(client, session["run_id"]) == []
