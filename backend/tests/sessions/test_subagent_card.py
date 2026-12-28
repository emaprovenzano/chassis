"""The card's subagents follow the run after a turn end too."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from session_helpers import WS_BASE_URL, create_session, send


def statuses(summary: dict[str, Any]) -> list[str]:
    return [agent["status"] for agent in summary.get("subagents") or ()]


def test_the_summary_follows_the_parent_resuming_after_a_turn_end(
    client: TestClient,
) -> None:
    """OpenCode closes its child when the parent may resume: the socket says so at once."""
    session_id = create_session(client)["run_id"]
    seen: list[list[str]] = []
    with client.websocket_connect(f"{WS_BASE_URL}/ws/sessions/{session_id}") as websocket:
        websocket.receive_json()  # snapshot
        send(client, session_id, "subagents")
        for _ in range(40):
            message = websocket.receive_json()
            if message.get("type") != "summary":
                continue
            seen.append(statuses(message["summary"]))
            if seen[-1] == ["done"]:
                break

    assert ["running"] in seen, seen
    assert seen[-1] == ["done"], seen
