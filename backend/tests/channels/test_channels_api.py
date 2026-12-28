"""The channel HTTP API: listing, state changes, message controls, draft confirm."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings
from chassis.runs.registry import RunRegistry
from chassis.sessions.errors import ProjectRefusal
from chassis.sessions.manager import SessionManager

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sessions"))
from fake_engine import FakeEngine  # noqa: E402

TOKEN = "channels-api-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8766


@pytest.fixture()
def app_env(tmp_path: Path):
    root = tmp_path / "project"
    meta = root / "demo-notes"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "demo"\n\n[project]\nid = "test-chan-0002"\n', encoding="utf-8", newline="\n"
    )
    connections = tmp_path / "connections.toml"
    connections.write_text(
        '[connections.deepseek]\nlabel = "DeepSeek"\nharness = "claude-code"\n'
        'enabled = true\nmodels = ["deepseek-v4-flash"]\n'
        'default_model = "deepseek-v4-flash"\n',
        encoding="utf-8",
        newline="\n",
    )
    key_file = tmp_path / ".keys"
    key_file.write_text(
        "export GATEWAY_KEY=secret-value-0123456789\n", encoding="utf-8", newline="\n"
    )
    settings = Settings(
        root=root,
        port=PORT,
        meta_dir=meta,
        state_dir=root / ".chassis",
        connections_file=connections,
        token=TOKEN,
    )
    catalog = ConnectionCatalog(connections)
    fake = FakeEngine()
    manager = SessionManager(
        registry=RunRegistry(settings.runs_dir),
        catalog=catalog,
        cwd=root,
        engine=fake,
        meta_dir=meta,
    )
    return settings, catalog, manager, fake


@pytest.fixture()
def client(app_env) -> Iterator[TestClient]:
    settings, catalog, manager, _fake = app_env
    app = create_app(settings, catalog=catalog, session_manager=manager)
    with TestClient(app, headers=AUTH, base_url=f"http://127.0.0.1:{PORT}") as test_client:
        yield test_client


def create(client: TestClient, **body) -> dict:
    response = client.post(
        "/api/sessions",
        json={"connection": "deepseek", "model": "deepseek-v4-flash", **body},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_draft_is_listed_confirmed_and_becomes_a_channel(client: TestClient) -> None:
    sender = create(client, kind="reasoning")
    target = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    draft = store.add_message(
        from_session=sender["run_id"],
        text="look at this",
        status="draft",
        draft_id="cd-api",
        target=json.dumps({"session": target["run_id"]}),
    )

    listed = client.get("/api/channels/drafts/cd-api")
    assert listed.status_code == 200
    assert listed.json()["text"] == "look at this"

    confirmed = client.post("/api/channels/drafts/cd-api/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["to"] == target["run_id"]
    assert body["status"] in ("pending", "delivered")
    assert store.get_message(draft.id).status in ("pending", "delivered")

    channels = client.get("/api/channels").json()
    assert [item["id"] for item in channels] == [body["channel"]]
    assert channels[0]["members"][0]["id"] in (sender["run_id"], target["run_id"])
    assert channels[0]["status"] == "open"
    assert channels[0]["loop_limit"] == 20

    paused = client.post(f"/api/channels/{body['channel']}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    resumed = client.post(f"/api/channels/{body['channel']}/resume")
    assert resumed.json()["status"] == "open"


def test_scope_projects_is_404_in_a_single_project_app(client: TestClient) -> None:
    assert client.get("/api/channels?scope=projects").status_code == 404


def test_message_edit_drop_and_close(client: TestClient) -> None:
    sender = create(client, kind="reasoning")
    target = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    channel = store.create_channel("ch-api", sender["run_id"], target["run_id"], sender["run_id"])
    message = store.add_message(
        channel_id=channel.id,
        from_session=sender["run_id"],
        to_session=target["run_id"],
        text="pending",
        status="pending",
    )

    edited = client.post(f"/api/channels/messages/{message.id}/edit", json={"text": "changed"})
    assert edited.status_code == 200
    assert store.get_message(message.id).text == "changed"

    dropped = client.post(f"/api/channels/messages/{message.id}/drop")
    assert dropped.status_code == 200
    assert store.get_message(message.id).status == "dropped"

    closed = client.post(f"/api/channels/{channel.id}/close", json={})
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"


def test_cancelling_a_draft_drops_it(client: TestClient) -> None:
    sender = create(client, kind="reasoning")
    target = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    draft = store.add_message(
        from_session=sender["run_id"],
        text="never mind",
        status="draft",
        draft_id="cd-cancel",
        target=json.dumps({"session": target["run_id"]}),
    )
    response = client.delete("/api/channels/drafts/cd-cancel")
    assert response.status_code == 200
    assert store.get_message(draft.id).status == "dropped"
    # The click repeated is not an error, and drops nothing else.
    again = client.delete("/api/channels/drafts/cd-cancel")
    assert again.status_code == 200
    assert again.json()["status"] == "dropped"


def test_unknown_drafts_and_channels_are_404(client: TestClient) -> None:
    assert client.get("/api/channels/drafts/nope").status_code == 404
    assert client.get("/api/channels/ch-nope/messages").status_code == 404
    assert client.post("/api/channels/ch-nope/pause").status_code == 404
    assert client.post("/api/channels/messages/999/drop").status_code == 404
    assert client.get("/api/gates/S-1/1/proj").status_code == 404


def test_messages_are_oldest_first_limited_to_the_newest_200_and_skip_drafts(
    client: TestClient,
) -> None:
    sender = create(client, kind="reasoning")
    target = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    channel = store.create_channel("ch-msgs", sender["run_id"], target["run_id"], sender["run_id"])
    for index in range(205):
        store.add_message(
            channel_id=channel.id,
            from_session=sender["run_id"],
            to_session=target["run_id"],
            text=f"m{index}",
            status="delivered" if index < 204 else "pending",
            kind="gate" if index == 204 else "message",
        )
    store.add_message(
        channel_id=channel.id,
        from_session=sender["run_id"],
        to_session=target["run_id"],
        text="never in a list",
        status="draft",
    )

    response = client.get(f"/api/channels/{channel.id}/messages")

    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 200
    assert [row["text"] for row in rows] == [f"m{index}" for index in range(5, 205)]
    assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)
    assert rows[0] == {
        "id": rows[0]["id"],
        "kind": "message",
        "from": sender["run_id"],
        "from_title": rows[0]["from_title"],
        "text": "m5",
        "status": "delivered",
        "created_at": rows[0]["created_at"],
        "delivered_at": None,
    }
    assert rows[-1]["kind"] == "gate"
    assert rows[-1]["status"] == "pending"
    assert all(row["text"] != "never in a list" for row in rows)


def test_a_refusal_at_invia_keeps_its_code_and_is_never_a_500(
    client: TestClient, monkeypatch
) -> None:
    """A ProjectRefusal on Invia reaches the card as a coded 400."""
    sender = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    store.add_message(
        from_session=sender["run_id"],
        text="go",
        status="draft",
        draft_id="cd-refused",
        target=json.dumps(
            {
                "new": {
                    "kind": "worker",
                    "connection": "deepseek",
                    "model": "deepseek-v4-flash",
                }
            }
        ),
    )

    async def refuse(**_kwargs) -> None:
        raise ProjectRefusal("ANTIGRAVITY_RESTRICTED", "p")

    monkeypatch.setattr(client.app.state.session_manager, "create", refuse)

    response = client.post("/api/channels/drafts/cd-refused/confirm", json={})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "ANTIGRAVITY_RESTRICTED"
    assert detail["params"] == {"project": "p"}


def test_a_failed_worker_start_at_invia_keeps_its_code_and_params(
    client: TestClient, app_env
) -> None:
    _settings, _catalog, _manager, fake = app_env
    sender = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    store.add_message(
        from_session=sender["run_id"],
        text="go",
        status="draft",
        draft_id="cd-start-failed",
        target=json.dumps(
            {
                "new": {
                    "kind": "worker",
                    "connection": "deepseek",
                    "model": "deepseek-v4-flash",
                }
            }
        ),
    )
    fake.start_error = RuntimeError("session/new: no answer within 60s")

    response = client.post("/api/channels/drafts/cd-start-failed/confirm", json={})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "engine_start_failed"
    assert detail["params"] == {"connection": "DeepSeek"}


def test_a_coded_model_refusal_at_invia_keeps_its_code(client: TestClient) -> None:
    sender = create(client, kind="reasoning")
    store = client.app.state.channels.store  # type: ignore[attr-defined]
    store.add_message(
        from_session=sender["run_id"],
        text="go",
        status="draft",
        draft_id="cd-gone-model",
        target=json.dumps(
            {"new": {"kind": "worker", "connection": "deepseek", "model": "gone-model"}}
        ),
    )

    response = client.post("/api/channels/drafts/cd-gone-model/confirm", json={})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "model_not_offered"
    assert detail["params"] == {"connection": "DeepSeek", "model": "gone-model"}
    assert "use one of these ids: deepseek-v4-flash" in detail["message"]
