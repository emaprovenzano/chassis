"""``/api/context``: scan, estimate, plan, confirm, apply; a model only after the estimates."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gather_helpers import acme, hash_tree, init_meta, make_service

from chassis.gather.router import router


@pytest.fixture()
def api(tmp_path: Path):  # noqa: ANN201
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, seen, _, _ = make_service(root, tmp_path)
    app = FastAPI()
    app.state.gather = service
    app.include_router(router)
    return TestClient(app), seen, hash_tree(tmp_path / "ws" / "acme-notes"), tmp_path


def test_scan_says_when_the_project_has_little_context(api) -> None:  # noqa: ANN001
    client, seen, _, _ = api
    body = client.get("/api/context/scan").json()
    assert body["little"] is True
    states = {i["label"]: i["state"] for i in body["items"]}
    assert states["workspace/acme-notes:old-context/architecture.md"] == "new"
    assert states["workspace/acme-notes:ops/chassis.toml"] == "skipped"
    assert seen == []


def test_scan_plan_confirm_apply(api) -> None:  # noqa: ANN001
    client, seen, sources, tmp_path = api
    estimate = client.post("/api/context/plan/estimate", json={}).json()
    assert estimate["tokens"] > 0 and estimate["calls"] == 1 and seen == []
    assert client.get("/api/context/plan").status_code == 404
    plan = client.post("/api/context/plan", json={}).json()
    assert {r["action"] for r in plan["rows"]} >= {"convert", "copy", "skip"}
    assert client.get("/api/context/plan").json()["rows"] == plan["rows"]
    before = len(seen)
    assert client.get("/api/context/apply/estimate").json()["calls"] >= 1
    assert len(seen) == before
    results = client.post("/api/context/apply").json()["results"]
    assert any(r["status"] == "done" for r in results)
    assert hash_tree(tmp_path / "ws" / "acme-notes") == sources
    assert client.get("/api/context/scan").json()["little"] is False


def test_errors_are_plain_statuses(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, model=False)
    app = FastAPI()
    app.state.gather = service
    app.include_router(router)
    client = TestClient(app)
    assert client.post("/api/context/plan/estimate", json={}).status_code == 409
    assert client.post("/api/context/plan", json={}).status_code == 409
    assert client.post("/api/context/apply").status_code == 404


def test_an_unusable_answer_is_a_bad_gateway(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, _, _, _ = make_service(root, tmp_path, lambda _p: "nope")
    app = FastAPI()
    app.state.gather = service
    app.include_router(router)
    assert TestClient(app).post("/api/context/plan", json={}).status_code == 502
