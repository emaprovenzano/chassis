"""Security behaviour of the chassis HTTP app."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from chassis import app as app_module
from chassis.app import create_app
from chassis.core.config import Settings

PORT = 8765
TOKEN = "fixed-test-token_123"
AUTH = {"x-chassis-token": TOKEN}
BASE_URL = f"http://127.0.0.1:{PORT}"


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    (tmp_path / ".chassis").mkdir()
    (tmp_path / ".chassis" / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-security-1"\n', encoding="utf-8", newline="\n"
    )
    return Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url=BASE_URL)


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_reports_root_and_meta_dir(client: TestClient, settings: Settings) -> None:
    data = client.get("/api/health", headers=AUTH).json()
    assert data["root"] == str(settings.root)
    assert data["meta_dir"] == str((settings.root / ".chassis").resolve())


def test_meta_dir_fallback(tmp_path: Path) -> None:
    (tmp_path / ".chassis").mkdir()
    (tmp_path / ".chassis" / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-security-2"\n', encoding="utf-8", newline="\n"
    )
    settings = Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")
    client = TestClient(create_app(settings), base_url=BASE_URL)
    data = client.get("/api/health", headers=AUTH).json()
    assert data["meta_dir"] == str((tmp_path / ".chassis").resolve())


def test_a_project_without_an_id_has_no_state_dir(tmp_path: Path) -> None:
    from chassis.core.discovery import DiscoveryError

    (tmp_path / ".chassis").mkdir()
    with pytest.raises(DiscoveryError, match="no id"):
        Settings(root=tmp_path, port=PORT, token=TOKEN)
    assert not (tmp_path / ".chassis" / "runs").exists()


@pytest.mark.parametrize(
    "host",
    ["evil.com", f"127.0.0.1:{PORT + 1}", "127.0.0.1", "localhost", "127.0.0.1.evil.com"],
)
def test_wrong_host_forbidden(client: TestClient, host: str) -> None:
    response = client.get("/api/health", headers={**AUTH, "Host": host})
    assert response.status_code == 403


def test_localhost_host_allowed(settings: Settings) -> None:
    client = TestClient(create_app(settings), base_url=f"http://localhost:{PORT}")
    assert client.get("/api/health", headers=AUTH).status_code == 200


def test_foreign_origin_post_forbidden(client: TestClient) -> None:
    response = client.post("/api/health", headers={**AUTH, "Origin": "http://evil.com"})
    assert response.status_code == 403


def test_same_origin_post_with_token_not_forbidden(client: TestClient) -> None:
    response = client.post("/api/health", headers={**AUTH, "Origin": BASE_URL})
    assert response.status_code != 403


def test_same_origin_post_without_token_unauthorized(client: TestClient) -> None:
    response = client.post("/api/health", headers={"Origin": BASE_URL})
    assert response.status_code == 401


def test_foreign_origin_get_allowed(client: TestClient) -> None:
    response = client.get("/api/health", headers={**AUTH, "Origin": "http://evil.com"})
    assert response.status_code == 200


def test_missing_token_unauthorized(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 401


def test_invalid_token_unauthorized(client: TestClient) -> None:
    assert client.get("/api/health", headers={"X-Chassis-Token": "wrong"}).status_code == 401
    client.cookies.set(f"chassis_token_{PORT}", "wrong")
    assert client.get("/api/health").status_code == 401


def test_static_token_in_the_query_is_refused_and_sets_no_cookie(client: TestClient) -> None:
    for path in ("/api/health", "/"):
        response = client.get(f"{path}?token={TOKEN}")
        assert response.status_code == 401
        assert "set-cookie" not in response.headers
    assert not client.cookies


def test_static_token_as_a_cookie_is_refused(client: TestClient) -> None:
    for name in (f"chassis_token_{PORT}", f"chassis_token_{PORT + 1}", "chassis_token"):
        client.cookies.set(name, TOKEN)
    assert client.get("/api/health").status_code == 401


def test_header_alone_succeeds(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Chassis-Token": TOKEN})
    assert response.status_code == 200


def test_websocket_foreign_origin_rejected(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        client.websocket_connect("/ws", headers={**AUTH, "Origin": "http://evil.com"}),
    ):
        pass
    assert exc_info.value.code == 1008


def _ui(path: Path) -> Path:
    path.mkdir(parents=True)
    (path / "index.html").write_text(
        "<!doctype html><title>chassis</title>", encoding="utf-8", newline="\n"
    )
    return path


@pytest.fixture()
def no_ui(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("CHASSIS_UI_DIR", raising=False)
    monkeypatch.setattr(app_module, "PACKAGED_UI", tmp_path / "no-static")


def test_ui_served_from_chassis_ui_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    monkeypatch.setenv("CHASSIS_UI_DIR", str(_ui(tmp_path / "dev-ui")))
    settings = Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")
    client = TestClient(create_app(settings), base_url=BASE_URL)
    response = client.get("/", headers=AUTH)
    assert response.status_code == 200
    assert "chassis" in response.text


def test_ui_served_from_the_package_without_a_frontend_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    monkeypatch.setattr(app_module, "PACKAGED_UI", _ui(tmp_path / "static"))
    settings = Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")
    client = TestClient(create_app(settings), base_url=BASE_URL)
    assert client.get("/", headers=AUTH).status_code == 200


def test_chassis_fe_dist_under_the_root_is_not_read(tmp_path: Path, no_ui: None) -> None:
    _ui(tmp_path / "demo-web" / "dist")
    settings = Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")
    client = TestClient(create_app(settings), base_url=BASE_URL)
    assert client.get("/", headers=AUTH).status_code == 503


def test_missing_ui_answers_503_page_and_api_stays_json(no_ui: None, client: TestClient) -> None:
    response = client.get("/", headers=AUTH)
    assert response.status_code == 503
    assert "build-ui.sh" in response.text
    missing = client.get("/api/nope", headers=AUTH)
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/json")


def test_me_reports_the_configured_user_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, client: TestClient
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    (tmp_path / "cfg" / "chassis").mkdir(parents=True)
    (tmp_path / "cfg" / "chassis" / "config.toml").write_text(
        '[user]\nname = "Ada"\n', encoding="utf-8", newline="\n"
    )
    assert client.get("/api/me", headers=AUTH).json() == {"name": "Ada"}


def _spa_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    ui = _ui(tmp_path / "ui")
    (ui / "assets").mkdir()
    (ui / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8", newline="\n")
    monkeypatch.setenv("CHASSIS_UI_DIR", str(ui))
    return TestClient(
        create_app(Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")),
        base_url=BASE_URL,
    )


def test_deep_link_answers_index_html(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    client = _spa_client(monkeypatch, tmp_path)
    for path in ("/p/alpha", "/p/alpha/s/123", "/add"):
        response = client.get(path, headers=AUTH)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert "<title>chassis</title>" in response.text


def test_the_page_is_revalidated_every_load_and_assets_are_not_touched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    """An update must show: index.html names the hashed bundle, so a cached copy is the old UI."""
    ui = _ui(tmp_path / "ui")
    (ui / "assets").mkdir()
    (ui / "assets" / "app-abc123.js").write_text("1", encoding="utf-8")
    monkeypatch.setenv("CHASSIS_UI_DIR", str(ui))
    client = TestClient(
        create_app(Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")),
        base_url=BASE_URL,
    )
    for path in ("/", "/p/alpha/s/123"):
        assert client.get(path, headers=AUTH).headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/assets/app-abc123.js", headers=AUTH).headers


def test_the_html_page_carries_the_content_security_policy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    """The page must not load an external image chosen by model text."""
    client = _spa_client(monkeypatch, tmp_path)
    for path in ("/", "/p/x/s/y"):
        response = client.get(path, headers=AUTH)
        assert response.headers["content-security-policy"] == app_module.CONTENT_SECURITY_POLICY
    assert "content-security-policy" not in client.get("/api/health", headers=AUTH).headers


def test_deep_link_still_needs_the_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    assert _spa_client(monkeypatch, tmp_path).get("/p/alpha/s/123").status_code == 401


def test_real_asset_is_served_as_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    response = _spa_client(monkeypatch, tmp_path).get("/assets/app.js", headers=AUTH)
    assert response.status_code == 200
    assert response.text == "console.log('app')"


def test_unknown_api_and_missing_asset_stay_404(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    client = _spa_client(monkeypatch, tmp_path)
    api = client.get("/api/unknown", headers=AUTH)
    assert api.status_code == 404
    assert api.headers["content-type"].startswith("application/json")
    assert client.get("/assets/missing.js", headers=AUTH).status_code == 404


def test_manifest_is_served_with_its_media_type(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    ui = _ui(tmp_path / "ui")
    (ui / "manifest.webmanifest").write_text('{"name": "chassis"}', encoding="utf-8", newline="\n")
    monkeypatch.setenv("CHASSIS_UI_DIR", str(ui))
    client = TestClient(
        create_app(Settings(root=tmp_path, port=PORT, token=TOKEN, state_dir=tmp_path / "state")),
        base_url=BASE_URL,
    )
    response = client.get("/manifest.webmanifest", headers=AUTH)
    assert response.status_code == 200
    assert "manifest+json" in response.headers["content-type"]


def test_a_document_navigation_without_a_login_gets_a_page_that_says_how_to_come_back(
    client: TestClient,
) -> None:
    """A browser tab or the installed app shows a readable page, not JSON."""
    response = client.get("/p/alpha", headers={"sec-fetch-dest": "document", "accept": "text/html"})
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("text/html")
    assert "chassis open" in response.text
    assert TOKEN not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_the_page_without_a_login_has_the_chassis_look_and_loads_nothing(
    client: TestClient,
) -> None:
    """Light and dark by the system, all inline, no dynamic text."""
    response = client.get("/p/alpha", headers={"sec-fetch-dest": "document", "accept": "text/html"})
    page = response.text

    assert "prefers-color-scheme:dark" in page and "--accent" in page
    assert "<script" not in page
    for loads in ("<link", "<img", "src=", "url(", "@import", "http://", "https://"):
        assert loads not in page
    # the same bytes every time: nothing from the request is put in the page
    other = client.get(
        "/p/beta?x=<b>hi</b>", headers={"sec-fetch-dest": "document", "accept": "text/html"}
    )
    assert other.text == page


def test_the_api_without_a_login_stays_json(client: TestClient) -> None:
    for path in ("/api/me", "/api/health"):
        response = client.get(path, headers={"accept": "text/html"})
        assert response.status_code == 401
        assert response.json() == {"detail": "missing or invalid token"}
    # a fetch from the page, not a navigation
    plain = client.get("/p/alpha", headers={"sec-fetch-dest": "empty", "accept": "*/*"})
    assert plain.status_code == 401
    assert plain.json() == {"detail": "missing or invalid token"}


def test_a_windows_style_path_does_not_make_an_api_path_fall_back(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_ui: None
) -> None:
    """StaticFiles hands over ``api\\unknown`` on Windows; it must still be a 404."""
    from chassis.app import SpaStaticFiles

    ui = _ui(tmp_path / "ui")
    files = SpaStaticFiles(directory=ui, html=True)
    scope = {"type": "http", "method": "GET", "headers": [], "path": "/api/unknown"}
    with pytest.raises(Exception) as caught:
        asyncio.run(files.get_response("api\\unknown", scope))
    assert getattr(caught.value, "status_code", None) == 404
