"""The agent's own slash commands, kept in the run and filtered for the composer."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from session_helpers import create_session, send, wait_status, wait_until


def commands_of(summary: dict[str, Any]) -> list[dict[str, Any]]:
    return summary.get("available_commands") or []


def wait_commands(client: TestClient, session_id: str) -> dict[str, Any]:
    def check() -> dict[str, Any] | None:
        summary = client.get(f"/api/runs/{session_id}").json()
        return summary if commands_of(summary) else None

    return wait_until(check, message="the commands never reached the summary")


def test_the_last_list_replaces_the_previous_one_and_the_filter_drops_the_rest(
    client: TestClient,
) -> None:
    session_id = create_session(client)["run_id"]

    send(client, session_id, "commands")
    wait_status(client, session_id, "idle")
    summary = wait_commands(client, session_id)

    # The second list replaced the first: the skill name and the command chassis drives are gone.
    assert [item["name"] for item in commands_of(summary)] == ["compact", "review"]
    assert commands_of(summary)[1]["hint"] == "<path>"
    assert commands_of(summary)[0]["description"] == "Compact the conversation"
