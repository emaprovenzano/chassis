"""App-level logging: one line per event at debug, and never a secret or a message text."""

from __future__ import annotations

import logging
import time

import pytest
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import logs


@pytest.fixture()
def client(settings, catalog, fake_engine):
    """The full app: a manager with the project's meta dir and its tools."""
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


SECRET = "sk-live-very-secret-value"


def test_configure_sets_the_level() -> None:
    logs.configure("debug")
    try:
        assert logging.getLogger("chassis").level == logging.DEBUG
        assert logging.getLogger("chassis.sessions").getEffectiveLevel() == logging.DEBUG
    finally:
        logs.configure("info")
    assert logging.getLogger("chassis").level == logging.INFO


def test_ai_supp_is_more_verbose_than_debug() -> None:
    assert logs.level_value("ai_supp") < logs.level_value("debug") < logs.level_value("info")
    assert logs.level_value("nope") == logging.INFO
    # uvicorn calls level 5 "TRACE"; configure() takes the name back for ours
    logging.addLevelName(logs.AI_SUPP, "TRACE")
    logs.configure("ai_supp")
    logging.getLogger("chassis").setLevel(logging.INFO)
    # the line says AI_SUPP even when uvicorn took the name back
    formatter = logs.LineFormatter()
    record = logging.LogRecord("chassis.x", logs.AI_SUPP, __file__, 1, "", None, None)
    record.session = "-"
    record.event = "http.request"
    assert " AI_SUPP chassis.x " in formatter.format(record)


def test_the_message_text_and_the_key_are_never_logged(
    caplog: pytest.LogCaptureFixture,
    client: TestClient,
    catalog: ConnectionCatalog,
) -> None:
    """A session lifecycle is logged; the text a user typed and the key are not."""
    logs.clear_secrets()
    # the key the project's connections use is a registered secret
    catalog.runtime(catalog.get("deepseek"))
    caplog.set_level(logging.DEBUG, logger="chassis")
    logs.configure("debug")
    try:
        run = client.post("/api/sessions", json={"kind": "reasoning"}).json()
        body = "a plan nobody should read in a log"
        client.post(f"/api/sessions/{run['run_id']}/messages", json={"text": body})
        client.post(f"/api/sessions/{run['run_id']}/close")
    finally:
        logs.configure("info")
        logs.clear_secrets()

    text = caplog.text
    created = [
        record for record in caplog.records if getattr(record, "event", "") == "session.created"
    ]
    assert created and created[0].session == run["run_id"]
    assert "kind=reasoning" in text
    sent = [record for record in caplog.records if getattr(record, "event", "") == "message.sent"]
    assert sent and f"chars={len(body)}" in sent[0].getMessage()
    assert body not in text  # the length is logged, the text is not
    assert SECRET not in text


def test_the_debug_line_for_a_turn_has_the_reason(
    caplog: pytest.LogCaptureFixture, client: TestClient
) -> None:
    caplog.set_level(logging.DEBUG, logger="chassis")
    logs.configure("debug")
    try:
        run = client.post("/api/sessions", json={"kind": "worker"}).json()
        client.post(f"/api/sessions/{run['run_id']}/messages", json={"text": "hello"})
        for _ in range(200):
            if any(getattr(record, "event", "") == "turn.end" for record in caplog.records):
                break
            time.sleep(0.01)
        client.post(f"/api/sessions/{run['run_id']}/close")
    finally:
        logs.configure("info")
    ends = [record for record in caplog.records if getattr(record, "event", "") == "turn.end"]
    assert ends and "reason=" in ends[0].getMessage()


def test_the_line_shape_is_key_value():
    import io

    formatter = logs.LineFormatter()
    record = logging.LogRecord(
        "chassis.sessions", logging.INFO, __file__, 1, "kind=worker", None, None
    )
    record.session = "S-1"
    record.event = "session.created"
    text = formatter.format(record)
    assert text.startswith("20")
    assert " INFO chassis.sessions " in text
    assert "session=S-1 event=session.created kind=worker" in text

    record.event = "with spaces"
    record.session = None
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(formatter)

    empty = logging.LogRecord("chassis.x", logs.AI_SUPP, __file__, 1, "", None, None)
    empty.session = "-"
    empty.event = "session.created"
    assert " AI_SUPP chassis.x " in formatter.format(empty)
