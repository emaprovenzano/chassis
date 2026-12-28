"""Shared constants and polling helpers for the session tests."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

KEY = "fake-deepseek-key-0123456789abcdef"
TOKEN = "sessions-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8766
BASE_URL = f"http://127.0.0.1:{PORT}"
WS_BASE_URL = f"ws://127.0.0.1:{PORT}"


def wait_until[T](
    predicate: Callable[[], T | None],
    *,
    timeout: float = 5.0,
    interval: float = 0.02,
    message: str | Callable[[], str] = "condition not met",
) -> T:
    """Poll *predicate* until it returns a truthy value or the timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(message() if callable(message) else message)


def wait_status(
    client: TestClient, session_id: str, status: str, *, timeout: float = 5.0
) -> dict[str, Any]:
    """Wait until the run's effective status equals *status*."""

    last: dict[str, Any] = {}

    def check() -> dict[str, Any] | None:
        response = client.get(f"/api/runs/{session_id}")
        if response.status_code != 200:
            last.update(http=response.status_code)
            return None
        run = response.json()
        last.update(status=run["effective_status"], error=run.get("error"))
        return run if run["effective_status"] == status else None

    # What the run was in, and why, when the wait gave up: a stuck run says so in the failure.
    message = f"status {status} not reached"
    return wait_until(check, timeout=timeout, message=lambda: f"{message}; last seen: {last}")


def events(client: TestClient, session_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/runs/{session_id}/events")
    assert response.status_code == 200
    return response.json()


def chunk_text(event: dict[str, Any]) -> str | None:
    """Text of a message/thought chunk event, ``None`` for anything else."""
    update = event.get("update") or {}
    if update.get("sessionUpdate") not in {
        "user_message_chunk",
        "agent_message_chunk",
        "agent_thought_chunk",
    }:
        return None
    return (update.get("content") or {}).get("text")


def tool_update_text(event: dict[str, Any]) -> str | None:
    """Joined text of a ``tool_call_update`` content, ``None`` for anything else."""
    update = event.get("update") or {}
    if update.get("sessionUpdate") != "tool_call_update":
        return None
    content = update.get("content") or []
    return "\n".join(
        item.get("content", {}).get("text", "")
        for item in content
        if isinstance(item, dict) and item.get("type") == "content"
    )


def wait_event(
    client: TestClient,
    session_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Wait until at least one event matches *predicate*."""

    def check() -> dict[str, Any] | None:
        return next((event for event in events(client, session_id) if predicate(event)), None)

    return wait_until(check, timeout=timeout, message="event not found")


def create_session(client: TestClient, **body: Any) -> dict[str, Any]:
    payload = {"connection": "deepseek", **body}
    response = client.post("/api/sessions", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def send(client: TestClient, session_id: str, text: str) -> Any:
    return client.post(f"/api/sessions/{session_id}/messages", json={"text": text})


def decide(
    client: TestClient,
    session_id: str,
    approval_id: str,
    decision: str,
    message: str | None = None,
) -> Any:
    body: dict[str, Any] = {"decision": decision}
    if message is not None:
        body["message"] = message
    return client.post(f"/api/sessions/{session_id}/approvals/{approval_id}", json=body)
