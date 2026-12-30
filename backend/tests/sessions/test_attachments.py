"""Sending attachments: copies with the session, run log metadata, first turn, trash."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from fake_engine import FakeEngine
from fastapi.testclient import TestClient
from session_helpers import create_session, events, send, wait_status

from chassis.core.config import Settings
from chassis.runs.registry import TRASH_DIR

PNG = b"\x89PNG\r\n\x1a\n" + b"image-bytes-for-attachment-test"
PDF = b"%PDF-1.7\nonly-a-test\n"


def upload(client: TestClient, name: str, body: bytes) -> dict[str, Any]:
    response = client.post(
        f"/api/attachments?name={name}",
        content=body,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def send_with(client: TestClient, session_id: str, text: str, attachments: list[str]) -> Any:
    return client.post(
        f"/api/sessions/{session_id}/messages",
        json={"text": text, "attachments": attachments},
    )


def jsonl(settings: Settings, session_id: str) -> str:
    return (settings.runs_dir / f"{session_id}.jsonl").read_text(encoding="utf-8")


def test_a_message_with_an_image_and_a_pdf_keeps_the_session_copies(
    client: TestClient, settings: Settings, fake_engine: FakeEngine
) -> None:
    image = upload(client, "pixel.png", PNG)
    pdf = upload(client, "doc.pdf", PDF)
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    response = send_with(client, session_id, "look", [image["id"], pdf["id"]])

    assert response.status_code == 202, response.text
    wait_status(client, session_id, "idle")
    users = [
        event
        for event in events(client, session_id)
        if (event.get("update") or {}).get("sessionUpdate") == "user_message_chunk"
    ]
    assert len(users) == 1
    update = users[0]["update"]
    assert update["content"] == {"type": "text", "text": "look"}
    assert update["attachments"] == [
        {
            "id": image["id"],
            "name": "pixel.png",
            "size": len(PNG),
            "mime": "image/png",
        },
        {"id": pdf["id"], "name": "doc.pdf", "size": len(PDF), "mime": "application/pdf"},
    ]
    files_dir = settings.runs_dir / f"{session_id}.files"
    assert (files_dir / image["id"] / "pixel.png").read_bytes() == PNG
    assert (files_dir / pdf["id"] / "doc.pdf").read_bytes() == PDF
    # The drafts are gone only after the send succeeded.
    assert not (settings.state_dir / "attachments" / image["id"]).exists()
    assert not (settings.state_dir / "attachments" / pdf["id"]).exists()

    sent = fake_engine.sessions[0].attach_calls
    assert len(sent) == 1 and [item.mime for item in sent[0]] == [
        "image/png",
        "application/pdf",
    ]
    assert sent[0][0].path == (files_dir / image["id"] / "pixel.png").resolve()
    assert sent[0][1].path == (files_dir / pdf["id"] / "doc.pdf").resolve()

    got = client.get(f"/api/sessions/{session_id}/attachments/{image['id']}")
    assert got.status_code == 200
    assert got.content == PNG
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith("inline;")
    pdf_res = client.get(f"/api/sessions/{session_id}/attachments/{pdf['id']}")
    assert pdf_res.headers["content-disposition"].startswith("attachment;")

    # Never the bytes or their base64 in the run log.
    log = jsonl(settings, session_id)
    for blob in (PNG, PDF):
        assert base64.b64encode(blob).decode("ascii") not in log
    assert log.count(json.dumps(image["id"])) >= 1


def test_a_message_of_files_only_takes_its_title_from_the_first_file(
    client: TestClient, settings: Settings
) -> None:
    uploaded = upload(client, "notes.txt", b"attachment text body")
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    response = client.post(
        f"/api/sessions/{session_id}/messages", json={"attachments": [uploaded["id"]]}
    )

    assert response.status_code == 202, response.text
    wait_status(client, session_id, "idle")
    summary = client.get(f"/api/runs/{session_id}").json()
    assert summary["title"] == "notes.txt"
    users = [
        event
        for event in events(client, session_id)
        if (event.get("update") or {}).get("sessionUpdate") == "user_message_chunk"
    ]
    assert users[0]["update"]["content"] == {"type": "text", "text": ""}
    assert users[0]["update"]["attachments"][0]["name"] == "notes.txt"
    assert "attachment text body" not in jsonl(settings, session_id)


def test_an_unknown_or_empty_request_is_refused_before_anything_is_sent(
    client: TestClient, settings: Settings, fake_engine: FakeEngine
) -> None:
    valid = upload(client, "keep.txt", b"keep me")
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    unknown = send_with(client, session_id, "hi", [valid["id"], "att-0000000000000000"])

    assert unknown.status_code == 404
    assert (settings.state_dir / "attachments" / valid["id"] / "keep.txt").exists()
    assert not (settings.runs_dir / f"{session_id}.files").exists()
    assert fake_engine.sessions[0].sent == []

    for body in (
        {},
        {"text": ""},
        {"text": "   "},
        {"text": "hi", "attachments": [f"att-{i:016x}" for i in range(21)]},
    ):
        assert client.post(f"/api/sessions/{session_id}/messages", json=body).status_code == 422


def test_a_refused_first_turn_keeps_the_drafts_and_drops_the_session_copies(
    client: TestClient, settings: Settings
) -> None:
    uploaded = upload(client, "keep.png", PNG)
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    response = send_with(client, session_id, "refuse", [uploaded["id"]])

    assert response.status_code == 502, response.text
    assert not (settings.runs_dir / f"{session_id}.meta.json").exists()
    assert not (settings.runs_dir / f"{session_id}.files").exists()
    assert not (settings.state_dir / TRASH_DIR / session_id).exists()
    # The form still has its file: the draft is there and usable again.
    assert (settings.state_dir / "attachments" / uploaded["id"] / "keep.png").exists()
    assert client.get(f"/api/attachments/{uploaded['id']}").status_code == 200

    second = create_session(client)["run_id"]
    wait_status(client, second, "idle")
    retried = send_with(client, second, "hello", [uploaded["id"]])
    assert retried.status_code == 202, retried.text
    wait_status(client, second, "idle")
    assert (settings.runs_dir / f"{second}.files" / uploaded["id"] / "keep.png").exists()
    assert not (settings.state_dir / "attachments" / uploaded["id"]).exists()


def test_trash_restore_and_purge_follow_the_session_files(
    client: TestClient, settings: Settings
) -> None:
    uploaded = upload(client, "file.pdf", PDF)
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")
    assert send_with(client, session_id, "hi", [uploaded["id"]]).status_code == 202
    wait_status(client, session_id, "idle")
    files_dir = settings.runs_dir / f"{session_id}.files"
    assert (files_dir / uploaded["id"] / "file.pdf").exists()

    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert not files_dir.exists()
    trashed = settings.state_dir / TRASH_DIR / session_id / f"{session_id}.files"
    assert (trashed / uploaded["id"] / "file.pdf").exists()
    assert client.get(f"/api/sessions/{session_id}/attachments/{uploaded['id']}").status_code == 404

    assert client.post(f"/api/trash/{session_id}/restore").status_code == 200
    assert (files_dir / uploaded["id"] / "file.pdf").exists()
    assert client.get(f"/api/sessions/{session_id}/attachments/{uploaded['id']}").status_code == 200

    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    purged = client.post("/api/trash/purge", json={"run_ids": [session_id]})
    assert purged.status_code == 200 and purged.json()["deleted"] == 1
    assert not (settings.state_dir / TRASH_DIR / session_id).exists()
    assert not files_dir.exists()


def test_sending_a_message_with_text_only_still_works(client: TestClient) -> None:
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    assert send(client, session_id, "hello").status_code == 202
    wait_status(client, session_id, "idle")
    assert client.get(f"/api/runs/{session_id}").status_code == 200


def test_the_session_copy_is_still_linked_when_hard_links_fail(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A filesystem without hard links (another drive) still gets a copy."""

    def no_link(*args: object, **kwargs: object) -> None:
        raise OSError("no hard links here")

    monkeypatch.setattr("chassis.attachments.service.os.link", no_link)
    uploaded = upload(client, "copy.txt", b"copy me")
    session_id = create_session(client)["run_id"]
    wait_status(client, session_id, "idle")

    assert send_with(client, session_id, "hi", [uploaded["id"]]).status_code == 202
    wait_status(client, session_id, "idle")
    copy = settings.runs_dir / f"{session_id}.files" / uploaded["id"] / "copy.txt"
    assert copy.read_bytes() == b"copy me"
    assert not copy.is_symlink()
