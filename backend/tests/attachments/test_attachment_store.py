"""Storing attachments: names, types, limits, the four routes and old drafts."""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.attachments import service as attachment_service
from chassis.attachments.service import (
    AttachmentNotFound,
    Attachments,
    clean_name,
)
from chassis.connections.catalog import ConnectionCatalog
from chassis.core.config import Settings

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
HTML = b"<!doctype html><script>alert(1)</script>"


def upload(
    client: TestClient, name: str, body: bytes, content_type: str = "application/octet-stream"
):
    return client.post(
        f"/api/attachments?name={name}", content=body, headers={"Content-Type": content_type}
    )


# -- names ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../x", "x"),
        ("..\\..\\secret.txt", "secret.txt"),
        ("C:\\x\\report.pdf", "report.pdf"),
        ("", "file"),
        ("..", "file"),
        (".", "file"),
        ("a/b/", "file"),
        ("trailing. ", "trailing"),
        ('a<b>c:d"e|f?g*h.txt', "a_b_c_d_e_f_g_h.txt"),
        ("control\x00\x1f\x7f.txt", "control___.txt"),
    ],
)
def test_names_keep_only_a_safe_last_component(raw: str, expected: str) -> None:
    assert clean_name(raw) == expected


def test_a_300_character_name_is_cut_keeping_the_extension() -> None:
    name = clean_name("a" * 300 + ".tar.gz")

    assert len(name) <= 120
    assert name.endswith(".gz")
    assert set(name) <= {"a", ".", "g", "z"}


# -- upload and download -------------------------------------------------


def test_upload_stores_a_private_draft_and_returns_its_metadata(
    client: TestClient, settings: Settings
) -> None:
    response = upload(client, "photo.png", PNG, content_type="text/plain")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "photo.png"
    assert body["size"] == len(PNG)
    # The type comes from the bytes, never from the browser's header.
    assert body["mime"] == "image/png"
    assert body["id"].startswith("att-")
    stored = settings.state_dir / "attachments" / body["id"] / "photo.png"
    assert stored.read_bytes() == PNG

    got = client.get(f"/api/attachments/{body['id']}")
    assert got.status_code == 200
    assert got.content == PNG
    assert got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith("inline;")

    assert client.delete(f"/api/attachments/{body['id']}").status_code == 204
    assert not stored.exists()
    assert client.get(f"/api/attachments/{body['id']}").status_code == 404


def test_the_type_falls_back_to_mimetypes_then_octet_stream(client: TestClient) -> None:
    pdf = upload(client, "report.pdf", b"%PDF-1.7 not really")
    assert pdf.json()["mime"] == "application/pdf"
    unknown = upload(client, "blob.unknownext", b"\x00\x01\x02")
    assert unknown.json()["mime"] == "application/octet-stream"


@pytest.mark.parametrize(
    ("name", "body", "mime"),
    [
        ("icon.svg", SVG, "image/svg+xml"),
        ("page.html", HTML, "text/html"),
        ("notes.txt", b"hello", "text/plain"),
    ],
)
def test_svg_and_html_are_never_inline(
    client: TestClient, name: str, body: bytes, mime: str
) -> None:
    uploaded = upload(client, name, body).json()
    assert uploaded["mime"] == mime

    got = client.get(f"/api/attachments/{uploaded['id']}")

    assert got.status_code == 200
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith("attachment;")
    assert got.content == body


def test_delete_and_get_unknown_or_malformed_ids(client: TestClient) -> None:
    assert client.delete("/api/attachments/att-0000000000000000").status_code == 204
    assert client.delete("/api/attachments/not-an-id").status_code == 204
    assert client.get("/api/attachments/att-0000000000000000").status_code == 404
    assert client.get("/api/attachments/not-an-id").status_code == 404


def test_an_upload_over_the_limit_leaves_nothing_on_disk(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(attachment_service, "MAX_FILE_BYTES", 100)

    response = upload(client, "big.bin", b"x" * 200)

    assert response.status_code == 413
    root = settings.state_dir / "attachments"
    assert not root.exists() or list(root.iterdir()) == []


def test_a_chunked_upload_over_the_limit_leaves_nothing_on_disk(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(attachment_service, "MAX_FILE_BYTES", 100)

    def body():
        yield b"x" * 70
        yield b"x" * 70

    response = client.post(
        "/api/attachments?name=big.bin",
        content=body(),
        headers={"Content-Type": "application/octet-stream"},
    )

    assert response.status_code == 413
    root = settings.state_dir / "attachments"
    assert not root.exists() or list(root.iterdir()) == []


# -- cleanup at start ----------------------------------------------------


def test_old_drafts_are_removed_at_start_and_fresh_ones_stay(
    client: TestClient, settings: Settings, catalog: ConnectionCatalog
) -> None:
    old = upload(client, "old.txt", b"old").json()
    fresh = upload(client, "fresh.txt", b"fresh").json()
    old_folder = settings.state_dir / "attachments" / old["id"]
    fresh_folder = settings.state_dir / "attachments" / fresh["id"]
    eight_days_ago = time.time() - 8 * 24 * 60 * 60
    os.utime(old_folder, (eight_days_ago, eight_days_ago))

    create_app(settings, catalog=catalog)

    assert not old_folder.exists()
    assert fresh_folder.is_dir()


def test_a_draft_is_one_folder_with_one_file(settings: Settings) -> None:
    attachments = Attachments(settings.state_dir)
    attachment_id = attachments.repo.create_folder("att-0123456789abcdef").name

    with pytest.raises(ValueError):
        attachments.repo.folder("../escape")
    assert attachments.repo.draft_file(attachment_id) is None
    assert attachments.repo.draft_file("att-ffffffffffffffff") is None
    with pytest.raises(AttachmentNotFound):
        attachments.draft_file(attachment_id)
