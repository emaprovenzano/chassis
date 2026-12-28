"""``ai_supp`` request lines and the ``POST /api/client-log`` the UI reports to."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from session_helpers import AUTH, BASE_URL, TOKEN

from chassis.app import create_app
from chassis.core import logs
from chassis.core.reqlog import RateLimiter, log_client_error


@pytest.fixture()
def client(settings, catalog, fake_engine):
    app = create_app(settings, catalog=catalog, engine=fake_engine)
    with TestClient(app, headers=AUTH, base_url=BASE_URL) as test_client:
        yield test_client


def at_ai_supp(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    logs.configure("ai_supp")


def test_every_request_is_one_line_at_ai_supp(
    caplog: pytest.LogCaptureFixture, client: TestClient
) -> None:
    at_ai_supp(caplog)
    try:
        client.get("/api/connections")
    finally:
        logs.configure("info")
    lines = [record for record in caplog.records if getattr(record, "event", "") == "http.request"]
    assert lines, caplog.text
    message = lines[-1].getMessage()
    assert "method=GET" in message
    assert "path=/api/connections" in message
    assert "status=200" in message
    assert "duration_ms=" in message


def test_an_error_request_carries_the_detail(
    caplog: pytest.LogCaptureFixture, client: TestClient
) -> None:
    at_ai_supp(caplog)
    try:
        client.post("/api/sessions", json={"kind": "chef"})
    finally:
        logs.configure("info")
    errors = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "http.request" and "status=422" in record.getMessage()
    ]
    assert errors
    assert "detail=" in errors[0].getMessage()


def test_a_401_is_logged_without_the_token(
    caplog: pytest.LogCaptureFixture, client: TestClient
) -> None:
    at_ai_supp(caplog)
    try:
        client.get("/api/connections", headers={"x-chassis-token": "wrong"})
    finally:
        logs.configure("info")
    line = [record for record in caplog.records if getattr(record, "event", "") == "http.request"][
        -1
    ]
    assert "status=401" in line.getMessage()
    assert "wrong" not in line.getMessage()
    assert TOKEN not in line.getMessage()


def test_nothing_is_logged_at_info(caplog: pytest.LogCaptureFixture, client: TestClient) -> None:
    caplog.set_level(logging.DEBUG, logger="chassis")
    logs.configure("info")
    client.get("/api/connections")
    assert not [
        record for record in caplog.records if getattr(record, "event", "") == "http.request"
    ]


def test_the_ui_can_report_an_error(caplog: pytest.LogCaptureFixture, client: TestClient) -> None:
    at_ai_supp(caplog)
    try:
        response = client.post(
            "/api/client-log",
            json={"path": "/api/runs", "status": 500, "message": "boom in the list"},
        )
    finally:
        logs.configure("info")
    assert response.status_code == 202
    lines = [record for record in caplog.records if getattr(record, "event", "") == "client.error"]
    assert lines
    message = lines[-1].getMessage()
    assert "path=/api/runs" in message
    assert "status=500" in message
    assert 'message="boom in the list"' in message


def test_a_token_or_a_login_code_in_the_query_never_reaches_the_log(
    caplog: pytest.LogCaptureFixture, client: TestClient
) -> None:
    """At ai_supp the request line carries the path only; uvicorn's access log is off."""
    at_ai_supp(caplog)
    try:
        client.get("/api/connections")
        client.get("/?code=one-time-login-code&tab=files")
        client.get("/api/runs?token=another-token-value&code=another-code")
    finally:
        logs.configure("info")
    text = caplog.text
    assert TOKEN not in text
    assert "one-time-login-code" not in text
    assert "another-token-value" not in text
    assert "another-code" not in text
    assert "path=/api/connections" in text
    assert "path=/api/runs" in text


def test_client_log_needs_the_token(client: TestClient) -> None:
    response = client.post(
        "/api/client-log", headers={"x-chassis-token": "wrong"}, json={"message": "x"}
    )
    assert response.status_code == 401


def test_the_rate_limit_drops_the_extra_lines(caplog: pytest.LogCaptureFixture) -> None:
    limiter = RateLimiter(limit=3, window_s=60)
    caplog.set_level(logs.AI_SUPP, logger="chassis")
    logs.configure("ai_supp")
    try:
        accepted = [log_client_error(limiter, path="/a", status=500, message="m") for _ in range(5)]
    finally:
        logs.configure("info")
    assert accepted == [True, True, True, False, False]
    dropped = [
        record
        for record in caplog.records
        if getattr(record, "event", "") == "client.error.dropped"
    ]
    assert dropped and "count=" in dropped[-1].getMessage()
