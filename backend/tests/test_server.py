"""The one server per user: login, project registry, dispatch and events."""

from __future__ import annotations

import asyncio
import errno
import json
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers
from starlette.websockets import WebSocketDisconnect

from chassis import server as server_mod
from chassis import window
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import discovery, safefs, tomlfile, userdirs
from chassis.core.auth import CodeStore, SessionStore
from chassis.core.config import AppSettings
from chassis.core.security import hash_token
from chassis.init import apply as init_apply
from chassis.init import init_project
from chassis.init import plan as init_plan
from chassis.memory import autosync, backup
from chassis.memory.usermem import UserMemory
from chassis.projects.hub import Hub
from chassis.projects.repository import (
    ProjectRegistry,
    display_name,
    memory_id_of,
    project_id,
)
from chassis.server import create_server_app
from chassis.tools.registry import Tools, memory_context, merge
from chassis.usage.service import UsageService

PORT = 8791
BASE = f"http://127.0.0.1:{PORT}"
#: The header token these tests know the plaintext of; the app never prints the real one.
TOKEN = "test-server-token_123"


def make_project(base: Path, name: str) -> Path:
    root = base / name
    meta = root / ".chassis"
    (meta / "memory").mkdir(parents=True)
    ident = f"{name}-0000-0000"
    (meta / "chassis.toml").write_text(
        f'name = "{name}"\n\n[project]\nid = "{ident}"\n', encoding="utf-8", newline="\n"
    )
    (meta / "memory" / "MEMORY.md").write_text("# Memory index\n", encoding="utf-8", newline="\n")
    return root


def git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


class Scheduled:
    """Stands in for ``AutoPush``: keeps what was scheduled."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, str, str | None]] = []

    def schedule(
        self,
        directory: Path,
        lock_path: Path | None = None,
        remote: str = "",
        branch: str | None = None,
    ) -> None:
        self.calls.append((directory, remote, branch))


@pytest.fixture(autouse=True)
def no_auto_push(monkeypatch: pytest.MonkeyPatch) -> Scheduled:
    """Adding a project may ask for a backup push: keep what was asked, no timer in a test."""
    scheduled = Scheduled()
    monkeypatch.setattr(autosync, "AUTO", scheduled)
    return scheduled


@pytest.fixture(autouse=True)
def no_system_refusals(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


@pytest.fixture()
def stack(tmp_path: Path):  # noqa: ANN201
    settings = AppSettings(port=PORT, claude_dir=tmp_path / "claude", token_hash=hash_token(TOKEN))
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    usage = UsageService(
        catalog,
        statusline_file=settings.statusline_file,
        store_file=settings.state_dir / "usage.json",
    )
    registry = ProjectRegistry(settings.config_dir / "projects.toml")
    hub = Hub(settings, registry, catalog, usage)
    app = create_server_app(settings, hub)
    return app, settings, registry, hub


@pytest.fixture()
def anon(stack) -> TestClient:  # noqa: ANN001
    return TestClient(stack[0], base_url=BASE, follow_redirects=False)


@pytest.fixture()
def client(stack, anon: TestClient) -> TestClient:  # noqa: ANN001
    code = CodeStore(stack[1].state_dir).issue()
    response = anon.get(f"/?code={code}")
    assert response.status_code == 303
    return anon


def test_the_ui_error_report_is_accepted_outside_a_project_too(
    stack,  # noqa: ANN001
    client: TestClient,
) -> None:
    body = {"path": "/api/projects/init-plan", "status": 409, "message": "x"}
    assert client.post("/api/client-log", json=body).status_code == 202
    assert TestClient(stack[0], base_url=BASE).post("/api/client-log", json=body).status_code == 401


# -- login ------------------------------------------------------------------


def test_requests_without_login_are_refused(anon: TestClient) -> None:
    assert anon.get("/api/projects").status_code == 401


def test_events_and_their_stats_need_the_login(stack, client: TestClient) -> None:  # noqa: ANN001
    stranger = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    for path in ("/api/events", "/api/events/stats"):
        assert stranger.get(path).status_code == 401
    stats = client.get("/api/events/stats").json()
    assert stats["subscribers"] == 0 and "last_tick_ms" in stats


def test_code_logs_in_once_and_the_redirect_carries_no_secret(
    stack,
    anon: TestClient,  # noqa: ANN001
) -> None:
    code = CodeStore(stack[1].state_dir).issue()

    first = anon.get(f"/?code={code}&x=1")

    assert first.status_code == 303
    assert first.headers["location"] == "/?x=1"
    assert code not in first.headers["location"]
    cookie = first.headers["set-cookie"]
    assert f"chassis_token_{PORT}=" in cookie
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert anon.get("/api/projects").status_code == 200  # the cookie works
    other = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    assert other.get(f"/?code={code}").status_code == 401  # single use


def test_expired_code_is_refused(stack, anon: TestClient) -> None:  # noqa: ANN001
    codes = CodeStore(stack[1].state_dir)
    code = codes.issue(ttl_s=60, now=time.time() - 120)
    assert anon.get(f"/?code={code}").status_code == 401


def test_the_session_cookie_lasts_seven_days_from_creation(stack, anon: TestClient) -> None:  # noqa: ANN001
    week = 7 * 24 * 3600
    code = CodeStore(stack[1].state_dir).issue()
    cookie = anon.get(f"/?code={code}").headers["set-cookie"]
    assert f"Max-Age={week}" in cookie
    store = SessionStore(stack[1].state_dir)
    now = time.time()
    secret = store.create(now=now)
    assert store.valid(secret, now=now + week - 1)
    assert not store.valid(secret, now=now + week + 1)
    old = store.create(now=now - 20 * 24 * 3600)  # a session from the 30-day era
    assert not store.valid(old, now=now)


def test_a_new_login_replaces_the_session_the_client_already_had(
    stack,  # noqa: ANN001
    anon: TestClient,
) -> None:
    first = CodeStore(stack[1].state_dir).issue()
    assert anon.get(f"/?code={first}").status_code == 303
    old = next(iter(anon.cookies.jar)).value
    assert SessionStore(stack[1].state_dir).valid(old) is True

    second = CodeStore(stack[1].state_dir).issue()
    assert anon.get(f"/?code={second}").status_code == 303

    store = SessionStore(stack[1].state_dir)
    assert store.valid(old) is False
    assert len(store.list()) == 1  # the new one, not the old one left behind
    fresh = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    fresh.cookies.set(f"chassis_token_{PORT}", old)
    assert fresh.get("/api/projects").status_code == 401


def test_a_login_without_a_cookie_adds_a_session(stack) -> None:  # noqa: ANN001
    one = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    two = TestClient(stack[0], base_url=BASE, follow_redirects=False)

    assert one.get(f"/?code={CodeStore(stack[1].state_dir).issue()}").status_code == 303
    assert two.get(f"/?code={CodeStore(stack[1].state_dir).issue()}").status_code == 303

    assert len(SessionStore(stack[1].state_dir).list()) == 2


def test_the_refused_code_count_restarts_after_it_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.core import security

    middleware = security.SecurityMiddleware(
        app=lambda scope, receive, send: None,
        port=PORT,
        token_hash="x",
        sessions=SessionStore(tmp_path),
        codes=CodeStore(tmp_path),
    )
    clock = iter([1000.0, 1061.0, 1061.0])
    monkeypatch.setattr(security, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    async def send(message: dict) -> None:
        return None

    async def refuse() -> None:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": b"code=not-a-code",
            "headers": [(b"host", f"127.0.0.1:{PORT}".encode())],
        }
        await middleware._exchange_code(scope, Headers(scope=scope), send)  # noqa: SLF001

    with caplog.at_level("WARNING"):
        asyncio.run(refuse())
        asyncio.run(refuse())  # a new minute: its own count
        asyncio.run(refuse())  # same minute: not logged again

    messages = [
        record.getMessage()
        for record in caplog.records
        if getattr(record, "event", "") == "code.refused"
    ]
    assert messages == ["count=1", "count=1"]


PAGE = {"sec-fetch-dest": "document", "accept": "text/html"}  # what a browser sends on a page load
CANON = f"http://chassis.localhost:{PORT}"


def test_chassis_localhost_is_an_allowed_host_and_origin(stack, anon: TestClient) -> None:  # noqa: ANN001
    code = CodeStore(stack[1].state_dir).issue()
    page = TestClient(stack[0], base_url=CANON, follow_redirects=False)
    response = page.get(f"/?code={code}&x=1", headers=PAGE)

    assert response.status_code == 303 and response.headers["location"] == "/?x=1"
    cookie = response.headers["set-cookie"]
    assert f"Max-Age={7 * 24 * 3600}" in cookie and "HttpOnly" in cookie
    assert page.get("/api/projects").status_code == 200
    assert page.post("/api/projects/refresh", headers={"origin": CANON}).status_code != 403
    for host in (f"chassis.localhost:{PORT + 1}", "chassis.localhost", "x.chassis.localhost"):
        assert page.get("/api/projects", headers={"host": host}).status_code == 403
    assert (
        page.post("/api/x", headers={"origin": f"http://evil.localhost:{PORT}"}).status_code == 403
    )


def test_a_page_load_on_another_host_is_sent_to_chassis_localhost_with_its_code(
    stack,  # noqa: ANN001
    anon: TestClient,
) -> None:
    code = CodeStore(stack[1].state_dir).issue()
    for host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
        response = anon.get(f"/p/abc?code={code}&x=1", headers={**PAGE, "host": host})

        assert response.status_code == 303
        assert response.headers["location"] == f"{CANON}/p/abc?code={code}&x=1"
        assert "set-cookie" not in response.headers  # no cookie for 127.0.0.1 or localhost
    # the code was not spent by the redirects
    page = TestClient(stack[0], base_url=CANON, follow_redirects=False)
    assert page.get(f"/?code={code}", headers=PAGE).status_code == 303
    assert page.get("/api/projects").status_code == 200


def test_the_cli_login_on_127_0_0_1_still_gets_its_cookie(stack, anon: TestClient) -> None:  # noqa: ANN001
    """The CLI is not a page load: it keeps talking to 127.0.0.1 and reads the cookie there."""
    code = CodeStore(stack[1].state_dir).issue()
    response = anon.get(f"/?code={code}")
    assert response.status_code == 303 and "chassis_token_" in response.headers["set-cookie"]
    assert anon.get("/api/projects").status_code == 200


def _second_browser(stack, user_agent: str):  # noqa: ANN001, ANN202
    browser = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    code = CodeStore(stack[1].state_dir).issue()
    response = browser.get(f"/?code={code}", headers={"user-agent": user_agent})
    assert response.status_code == 303
    return browser


def test_the_login_routes_list_this_session_and_end_another(
    stack,  # noqa: ANN001
    client: TestClient,
) -> None:
    other = _second_browser(stack, "Mozilla/5.0 (X11; Linux x86_64) Firefox/140.0")

    listed = client.get("/api/logins").json()["sessions"]
    assert len(listed) == 2 and [row["current"] for row in listed].count(True) == 1
    mine = next(row for row in listed if row["current"])
    firefox = next(row for row in listed if not row["current"])
    assert (firefox["kind"], firefox["label"]) == ("browser", "Firefox · Linux")
    assert mine["kind"] == "browser" and mine["created"].endswith("+00:00")
    assert mine["id"] != firefox["id"]

    assert client.delete(f"/api/logins/{firefox['id']}").status_code == 204
    assert other.get("/api/projects").status_code == 401  # its next page load asks to sign in
    missing = client.delete(f"/api/logins/{firefox['id']}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "LOGIN_NOT_FOUND"

    listed = client.get("/api/logins").json()["sessions"]
    assert len(listed) == 1 and listed[0]["id"] == mine["id"]
    assert client.delete(f"/api/logins/{mine['id']}").status_code == 204  # its own too
    assert client.get("/api/projects").status_code == 401


def test_revoke_others_keeps_this_session_and_ends_the_rest(
    stack,  # noqa: ANN001
    client: TestClient,
) -> None:
    other = _second_browser(stack, "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0 Edg/120.0")

    reply = client.post("/api/logins/revoke-others")

    assert reply.status_code == 200 and reply.json()["ended"] == 1
    assert client.get("/api/projects").status_code == 200
    assert other.get("/api/projects").status_code == 401
    listed = client.get("/api/logins").json()["sessions"]
    assert len(listed) == 1 and listed[0]["current"] is True


def test_a_header_token_request_has_no_current_session(stack) -> None:  # noqa: ANN001
    _second_browser(stack, "Mozilla/5.0 (X11; Linux x86_64) Firefox/140.0")
    token_client = TestClient(stack[0], base_url=BASE, follow_redirects=False)
    auth = {"x-chassis-token": TOKEN}

    listed = token_client.get("/api/logins", headers=auth).json()["sessions"]
    assert listed and all(not row["current"] for row in listed)
    refused = token_client.post("/api/logins/revoke-others", headers=auth)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "NO_CURRENT_LOGIN"


def test_ip_urls_keeps_the_page_load_on_127_0_0_1(
    stack,  # noqa: ANN001
    anon: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (userdirs.config_dir()).mkdir(parents=True, exist_ok=True)
    (userdirs.config_dir() / "config.toml").write_text(
        "[server]\nip_urls = true\n", encoding="utf-8", newline="\n"
    )
    assert userdirs.ui_host() == "127.0.0.1"
    page = TestClient(create_server_app(stack[1], stack[3]), base_url=BASE, follow_redirects=False)
    code = CodeStore(stack[1].state_dir).issue()
    response = page.get(f"/?code={code}", headers=PAGE)
    assert response.status_code == 303 and response.headers["location"] == "/"
    assert "chassis_token_" in response.headers["set-cookie"]


def test_the_ui_host_is_chassis_localhost_by_default() -> None:
    assert userdirs.ui_host() == "chassis.localhost"
    assert userdirs.ui_host({"server": {"ip_urls": False}}) == "chassis.localhost"
    assert userdirs.ui_host({"server": {"ip_urls": "yes"}}) == "chassis.localhost"
    assert userdirs.ui_host({"server": {"ip_urls": True}}) == "127.0.0.1"


def test_a_program_holding_ipv6_stops_the_start() -> None:
    from chassis.commands import server as server_cmd

    holder = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    try:
        holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        holder.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        holder.bind(("::1", 0))
    except OSError:
        holder.close()
        pytest.skip("no IPv6 loopback here")
    holder.listen()
    try:
        with pytest.raises(RuntimeError, match=r"\[::1\]:\d+ is already in use"):
            server_cmd._bind(holder.getsockname()[1])  # noqa: SLF001
    finally:
        holder.close()


def test_port_held_is_true_for_eaddrinuse() -> None:
    from chassis.commands import server as server_cmd

    assert server_cmd._port_held(OSError(errno.EADDRINUSE, "x"))  # noqa: SLF001


def test_on_windows_an_exclusive_bind_refusal_is_a_held_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from chassis.commands import server as server_cmd

    monkeypatch.setattr(sys, "platform", "win32")
    held = OSError(errno.EACCES, "x")
    held.winerror = 10013
    other = OSError(errno.EACCES, "x")
    other.winerror = 10022
    assert server_cmd._port_held(held)  # noqa: SLF001
    assert not server_cmd._port_held(other)  # noqa: SLF001


def test_without_ipv6_it_logs_that_it_listens_on_127_0_0_1_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from chassis.commands import server as server_cmd

    real = server_cmd._listen  # noqa: SLF001

    def listen(family, address, port):  # noqa: ANN001, ANN202
        if family == socket.AF_INET6:
            raise OSError(errno.EAFNOSUPPORT, "Address family not supported by protocol")
        return real(family, address, port)

    monkeypatch.setattr(server_cmd, "_listen", listen)
    with caplog.at_level("WARNING"):
        socks = server_cmd._bind(0)  # noqa: SLF001
    try:
        assert [sock.getsockname()[0] for sock in socks] == ["127.0.0.1"]
        assert "Address family not supported" in caplog.text
        assert "127.0.0.1 only" in caplog.text
        assert any(getattr(record, "event", "") == "ipv6.off" for record in caplog.records)
    finally:
        for sock in socks:
            sock.close()


def test_session_survives_a_server_restart_and_dies_with_token_reset(
    stack,
    client: TestClient,  # noqa: ANN001
) -> None:
    secret = next(iter(client.cookies.jar)).value
    assert SessionStore(stack[1].state_dir).valid(secret)
    fresh = TestClient(create_server_app(stack[1], stack[3]), base_url=BASE)
    fresh.cookies.set(f"chassis_token_{PORT}", secret)
    assert fresh.get("/api/projects").status_code == 200
    SessionStore(stack[1].state_dir).revoke_all()
    assert fresh.get("/api/projects").status_code == 401


def test_code_and_session_files_hold_no_plaintext(stack, client: TestClient) -> None:  # noqa: ANN001
    secret = next(iter(client.cookies.jar)).value
    for path in stack[1].state_dir.rglob("*"):
        if path.is_file():
            assert secret not in path.read_text(encoding="utf-8")


# -- registry and dispatch ----------------------------------------------------


def test_projects_run_side_by_side_under_their_own_routes(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    a = registry.add(make_project(tmp_path, "alpha"))
    b = registry.add(make_project(tmp_path, "beta"))

    assert client.get(f"/api/p/{a.id}/project").json()["name"] == "alpha"
    assert client.get(f"/api/p/{b.id}/project").json()["name"] == "beta"
    assert client.get(f"/api/p/{a.id}/runs").json() == []
    assert client.get(f"/api/p/{b.id}/memory").status_code == 200
    # the single-project route names no longer exist at the top level
    assert client.get("/api/runs").status_code == 404


def test_unknown_and_unavailable_projects(stack, client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    _, _, registry, _ = stack
    gone = registry.add(make_project(tmp_path, "gone"))
    assert client.get("/api/p/nope-000000/project").status_code == 404
    shutil.rmtree(tmp_path / "gone")

    assert client.get(f"/api/p/{gone.id}/project").status_code == 409
    listing = client.get("/api/projects").json()
    assert [(p["id"], p["available"]) for p in listing] == [(gone.id, False)]
    assert registry.get(gone.id).path == (tmp_path / "gone").resolve()  # never removed silently


def test_unknown_project_websocket_closes(stack, client: TestClient) -> None:  # noqa: ANN001
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        client.websocket_connect("/ws/p/nope-000000/runs/x"),
    ):
        pass
    assert exc.value.code == 1008


def test_listing_gives_the_card_facts(stack, client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    (root / ".chassis" / "memory" / "todo.md").write_text(
        "---\nname: todo\ntype: project\ndescription: d\nupdated: 2026-10-24\n---\n"
        "## Doing\n\n## Next\n- [P1] first Do the first thing [stated]\n\n## Done\n",
        encoding="utf-8",
        newline="\n",
    )
    entry = registry.add(root)

    (card,) = client.get("/api/projects").json()

    assert card["id"] == entry.id and card["name"] == "alpha" and card["available"]
    assert card["running"] == 0 and card["needs_you"] == 0 and card["dirty"] is False
    assert card["top_todo"]["id"] == "first"


def test_a_repo_next_to_others_is_planned_as_the_project_with_no_question(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    git_repo(tmp_path / "ws" / "web")
    api = git_repo(tmp_path / "ws" / "api")

    plan = client.post("/api/projects/init-plan", json={"path": str(api)}).json()
    assert plan["root"] == str(api)
    assert "question" not in plan and "siblings" not in plan
    parent = client.post("/api/projects/init-plan", json={"path": str(tmp_path / "ws")}).json()
    assert parent["root"] == str(tmp_path / "ws")


def test_refusals_and_plan_warnings_carry_a_code_and_parameters(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system = tmp_path / "sys"
    inside = git_repo(system / "app")
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", (str(system),))

    refused = client.post("/api/projects/init-plan", json={"path": str(inside)})
    detail = refused.json()["detail"]
    assert refused.status_code == 400
    assert detail["code"] == "refuse_system"
    assert detail["params"] == {"path": str(inside.resolve()), "system": str(system)}
    assert detail["message"].startswith("refusing ")  # the English text stays for the CLI

    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    repo = git_repo(tmp_path / "work" / "shop")
    (repo / "src").mkdir()
    plan = client.post("/api/projects/init-plan", json={"path": str(repo / "src")}).json()
    assert plan["warnings"] == [
        {
            "code": "inside_repo",
            "params": {"path": str((repo / "src").resolve()), "repo": str(repo.resolve())},
            "text": f"{(repo / 'src').resolve()} is inside the git repo {repo.resolve()}: "
            "using the repo as root",
        }
    ]


def test_add_project_runs_the_same_init_plan_as_the_cli(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    repo = git_repo(tmp_path / "work" / "shop")

    plan = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()
    assert plan["root"] == str(repo) and plan["meta"].endswith(".chassis")
    assert {s["path"] for s in plan["steps"]} >= {".mcp.json", "CLAUDE.md", ".chassis"}
    assert not (repo / ".chassis").exists()  # planning writes nothing
    assert plan["already_registered"] is None

    created = client.post("/api/projects", json={"trusted": True, "path": str(repo)})
    assert created.status_code == 201
    card = created.json()
    assert card["name"] == "shop" and card["available"]
    assert (repo / ".chassis" / "chassis.toml").exists()
    assert [p["id"] for p in client.get("/api/projects").json()] == [card["id"]]
    again = client.post("/api/projects", json={"trusted": True, "path": str(repo)}).json()
    assert again["id"] == card["id"]  # registering twice is one project
    _, _, registry, _ = stack
    before = registry.path.read_text(encoding="utf-8")
    replanned = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()
    assert replanned["already_registered"] == {"id": card["id"], "name": "shop"}
    assert registry.path.read_text(encoding="utf-8") == before  # a check never writes

    assert client.delete(f"/api/projects/{card['id']}").status_code == 200
    assert client.get("/api/projects").json() == []
    assert (repo / ".chassis").is_dir()  # removing never deletes anything


def test_add_project_refuses_what_init_refuses(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "plain").mkdir()
    response = client.post("/api/projects", json={"trusted": True, "path": str(tmp_path / "plain")})
    assert response.status_code == 409
    assert "not a git repo" in response.json()["detail"]
    home = tmp_path / "home"
    assert (
        client.post("/api/projects", json={"trusted": True, "path": str(home)}).status_code == 400
    )

    # Under a test root the endpoint refuses a folder outside it, with a 400
    monkeypatch.setattr(init_apply, "TEST_TEMP_DIRS", ())
    real = tmp_path / "real-project"
    real.mkdir()
    refused = client.post("/api/projects", json={"trusted": True, "path": str(real)})
    assert refused.status_code == 400
    assert "outside the test root" in refused.json()["detail"]
    assert not (real / ".chassis").exists()


def bare_backup(tmp_path: Path) -> Path:
    """An empty bare repository: the backup of every memory in a test."""
    remote = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    return remote


def push_memory(meta: Path, ident: str, remote: Path) -> None:
    """Push the memory in *meta* as the ``project/<id>`` branch of *remote*."""
    subprocess.run(
        ["git", "-C", str(meta), "push", "-q", str(remote), f"HEAD:refs/heads/project/{ident}"],
        check=True,
    )


def memory_branch(tmp_path: Path, name: str = "shop") -> tuple[str, Path]:
    """A project memory with content on its branch of a bare backup repository."""
    source = git_repo(tmp_path / "backup-src" / name)
    init_project(source, new_repo=True)
    meta = source / ".chassis"
    (meta / "memory" / "project.md").write_text("Imported vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "vision"], check=True)
    ident = discovery.project_id(source)
    assert ident is not None
    remote = bare_backup(tmp_path)
    push_memory(meta, ident, remote)
    return ident, remote


def test_add_project_with_a_chosen_memory_restores_that_branch_and_its_memory_id(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )

    folder = git_repo(tmp_path / "work" / "app")
    response = client.post(
        "/api/projects", json={"trusted": True, "path": str(folder), "restore": f"project/{ident}"}
    )

    assert response.status_code == 201
    card = response.json()
    assert card["id"] != ident and registry.get(card["id"]).memory_id == ident
    assert card["context_written"] is True
    assert (folder / ".chassis" / "memory" / "project.md").read_text() == "Imported vision.\n"
    assert [p["id"] for p in client.get("/api/projects").json()] == [card["id"]]


def test_import_memory_replaces_a_memory_still_on_its_empty_templates(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "app")
    card = client.post("/api/projects", json={"trusted": True, "path": str(folder)}).json()

    response = client.post(
        f"/api/projects/{card['id']}/memory-import",
        json={"branch": f"project/{ident}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == card["id"]
    assert registry.get(card["id"]).memory_id == ident
    assert (folder / ".chassis" / "memory" / "project.md").read_text() == "Imported vision.\n"
    assert [p["id"] for p in client.get("/api/projects").json()] == [card["id"]]
    kept = subprocess.run(
        ["git", "-C", str(folder / ".chassis"), "branch", "--list", "before-import-*"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert kept == ""


def test_import_memory_refuses_content_until_confirmed_and_then_keeps_it_as_a_branch(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "app")
    card = client.post("/api/projects", json={"trusted": True, "path": str(folder)}).json()
    meta = folder / ".chassis"
    (meta / "memory" / "project.md").write_text("My own vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "mine"], check=True)
    body = {"branch": f"project/{ident}"}

    refused = client.post(f"/api/projects/{card['id']}/memory-import", json=body)

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "memory_has_content"
    assert (meta / "memory" / "project.md").read_text() == "My own vision.\n"

    done = client.post(f"/api/projects/{card['id']}/memory-import", json={**body, "confirm": True})

    assert done.status_code == 200 and done.json()["id"] == card["id"]
    assert registry.get(card["id"]).memory_id == ident
    assert (meta / "memory" / "project.md").read_text() == "Imported vision.\n"
    kept = subprocess.run(
        ["git", "-C", str(meta), "branch", "--list", "before-import-*"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert kept.startswith("before-import-")
    assert (
        "My own vision."
        in subprocess.run(
            ["git", "-C", str(meta), "show", f"{kept}:memory/project.md"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )


def test_add_project_with_a_waiting_memory_from_a_bundle_file(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """A project restored from a .bundle in the memory step is importable with no repository."""
    _, settings, registry, _ = stack
    source = git_repo(tmp_path / "src" / "shop")
    init_project(source, new_repo=True)
    meta = source / ".chassis"
    (meta / "memory" / "project.md").write_text("From the bundle.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "memory: vision"], check=True)
    ident = discovery.project_id(source)
    assert ident is not None
    bundle = tmp_path / "mem.bundle"
    backup.export_bundle([backup.Store(f"project/{ident}", meta, None, "shop")], bundle)
    backup.add_restorable(settings.state_dir, ident, "shop", str(bundle))
    folder = git_repo(tmp_path / "work" / "app")

    response = client.post(
        "/api/projects", json={"trusted": True, "path": str(folder), "restore": f"project/{ident}"}
    )

    assert response.status_code == 201
    card = response.json()
    assert registry.get(card["id"]).memory_id == ident
    assert (folder / ".chassis" / "memory" / "project.md").read_text() == "From the bundle.\n"


def branches_of(meta: Path, pattern: str) -> str:
    """The branches of the memory repo that match *pattern*, stripped."""
    return subprocess.run(
        ["git", "-C", str(meta), "branch", "--list", pattern],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def test_add_project_imports_a_memory_into_a_folder_that_already_has_one(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """An existing ``.chassis/`` takes the chosen memory with the Settings import rules."""
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "app")
    init_project(folder, new_repo=True)  # the folder already has its empty templates
    plan = client.post("/api/projects/init-plan", json={"path": str(folder)}).json()
    assert plan["repair"] is True and plan["memory_has_content"] is False

    response = client.post(
        "/api/projects", json={"trusted": True, "path": str(folder), "restore": f"project/{ident}"}
    )

    assert response.status_code == 201
    card = response.json()
    assert card["context_written"] is True
    assert registry.get(card["id"]).memory_id == ident
    meta = folder / ".chassis"
    assert (meta / "memory" / "project.md").read_text() == "Imported vision.\n"
    assert branches_of(meta, "before-import-*") == ""  # templates only: nothing to keep


def test_add_project_over_a_memory_with_content_needs_the_confirmation_and_keeps_it(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """Content is refused before anything is written, then kept as ``before-import-*``."""
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "app")
    init_project(folder, new_repo=True)
    meta = folder / ".chassis"
    (meta / "memory" / "project.md").write_text("My own vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "mine"], check=True)
    plan = client.post("/api/projects/init-plan", json={"path": str(folder)}).json()
    assert plan["memory_has_content"] is True
    body = {"path": str(folder), "restore": f"project/{ident}", "trusted": True}

    refused = client.post("/api/projects", json=body)

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "memory_has_content"
    assert (meta / "memory" / "project.md").read_text() == "My own vision.\n"
    assert client.get("/api/projects").json() == []  # nothing was added either

    done = client.post("/api/projects", json={**body, "confirm": True})

    assert done.status_code == 201
    card = done.json()
    assert card["context_written"] is True
    assert registry.get(card["id"]).memory_id == ident
    assert (meta / "memory" / "project.md").read_text() == "Imported vision.\n"
    kept = branches_of(meta, "before-import-*")
    assert kept.startswith("before-import-")
    assert (
        "My own vision."
        in subprocess.run(
            ["git", "-C", str(meta), "show", f"{kept}:memory/project.md"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )


def test_add_project_without_a_memory_leaves_an_existing_one_untouched(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """The choice "None" in the import menu keeps the memory the folder already has."""
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "app")
    init_project(folder, new_repo=True)
    meta = folder / ".chassis"
    (meta / "memory" / "project.md").write_text("My own vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "mine"], check=True)

    response = client.post("/api/projects", json={"trusted": True, "path": str(folder)})

    assert response.status_code == 201
    card = response.json()
    assert (meta / "memory" / "project.md").read_text() == "My own vision.\n"
    assert registry.get(card["id"]).memory_id != ident
    assert branches_of(meta, "before-import-*") == ""


def test_add_of_a_folder_with_its_own_branch_imports_it_and_keeps_it(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """A folder added with its own memory comes back from the backup."""
    _, settings, registry, _ = stack
    folder = git_repo(tmp_path / "work" / "petclinic")
    init_project(folder, new_repo=True)
    meta = folder / ".chassis"
    (meta / "memory" / "project.md").write_text("Petclinic vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "vision"], check=True)
    ident = discovery.project_id(folder)
    assert ident is not None
    remote = bare_backup(tmp_path)
    push_memory(meta, ident, remote)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    (meta / "memory" / "project.md").write_text("My local vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "local"], check=True)

    response = client.post(
        "/api/projects",
        json={"trusted": True, "path": str(folder), "restore": f"project/{ident}", "confirm": True},
    )

    assert response.status_code == 201
    card = response.json()
    assert registry.get(card["id"]).memory_id == ident
    assert (meta / "memory" / "project.md").read_text() == "Petclinic vision.\n"
    kept = branches_of(meta, "before-import-*")
    assert kept.startswith("before-import-")
    assert (
        "My local vision."
        in subprocess.run(
            ["git", "-C", str(meta), "show", f"{kept}:memory/project.md"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )


def test_add_refuses_the_branch_of_another_registered_project(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """Only the project's own branch comes back; another registered id is refused."""
    _, settings, registry, _ = stack
    ident, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    shop = client.post(
        "/api/projects", json={"trusted": True, "path": str(tmp_path / "backup-src" / "shop")}
    ).json()
    other = git_repo(tmp_path / "work" / "other")

    response = client.post(
        "/api/projects", json={"trusted": True, "path": str(other), "restore": f"project/{ident}"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "shop is already on this machine"
    assert [p["id"] for p in client.get("/api/projects").json()] == [shop["id"]]
    assert registry.get(shop["id"]).memory_id == ident


def test_a_refused_add_leaves_no_project_registered(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """Every refusal of an add runs before the registry is written."""
    _, settings, registry, _ = stack
    folder = git_repo(tmp_path / "work" / "app")

    no_backup = client.post(
        "/api/projects", json={"trusted": True, "path": str(folder), "restore": "project/x"}
    )

    assert no_backup.status_code == 400
    assert no_backup.json()["detail"] == "no backup repository set"

    _, remote = memory_branch(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    missing = client.post(
        "/api/projects", json={"trusted": True, "path": str(folder), "restore": "project/nope"}
    )

    assert missing.status_code == 400
    assert missing.json()["detail"] == "not in the backup: project/nope"
    assert client.get("/api/projects").json() == []


def test_add_of_a_folder_with_an_existing_memory_schedules_its_missing_branch(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
    no_auto_push: Scheduled,
) -> None:
    """A folder added with its own ``.chassis/`` commits nothing, so its push is asked
    here."""
    _, settings, registry, _ = stack
    _, remote = memory_branch(tmp_path)  # the backup holds another project's branch
    folder = git_repo(tmp_path / "work" / "demo")
    init_project(folder, new_repo=True)
    # The setup commits schedule a push of their own: the backup is set after them, so the one
    # call counted below is the add's.
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    ident = discovery.project_id(folder)
    assert ident is not None

    response = client.post("/api/projects", json={"trusted": True, "path": str(folder)})

    assert response.status_code == 201
    assert len(no_auto_push.calls) == 1
    directory, name, branch = no_auto_push.calls[0]
    assert directory == (folder / ".chassis").resolve()
    assert name == backup.BACKUP_REMOTE
    assert branch == backup.project_branch(ident)
    assert registry.get(response.json()["id"]).memory_id == ident


def test_add_of_a_folder_whose_branch_is_in_the_backup_schedules_nothing(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
    no_auto_push: Scheduled,
) -> None:
    """The backup already holds the memory: no push is scheduled."""
    _, settings, _, _ = stack
    folder = git_repo(tmp_path / "work" / "demo")
    init_project(folder, new_repo=True)
    meta = folder / ".chassis"
    (meta / "memory" / "project.md").write_text("Demo vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "vision"], check=True)
    ident = discovery.project_id(folder)
    assert ident is not None
    remote = bare_backup(tmp_path)
    push_memory(meta, ident, remote)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )

    response = client.post("/api/projects", json={"trusted": True, "path": str(folder)})

    assert response.status_code == 201
    assert no_auto_push.calls == []


def test_saving_project_settings_commits_chassis_toml_and_schedules_the_backup(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
    no_auto_push: Scheduled,
) -> None:
    _, settings, registry, _ = stack
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)
    card = client.post("/api/projects", json={"trusted": True, "path": str(repo)}).json()
    remote = bare_backup(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    meta = repo / ".chassis"
    base = f"/api/p/{card['id']}/project-settings"
    no_auto_push.calls.clear()
    head = subprocess.run(
        ["git", "-C", str(meta), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()

    saved = client.put(base, json={"git": {"merge": "no-ff"}})

    assert saved.status_code == 200
    after = subprocess.run(
        ["git", "-C", str(meta), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert after != head
    assert (
        subprocess.run(
            ["git", "-C", str(meta), "log", "-1", "--format=%s"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        == "chassis: project settings"
    )
    shown = subprocess.run(
        ["git", "-C", str(meta), "show", "HEAD:chassis.toml"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert 'merge = "no-ff"' in shown
    ident = registry.get(card["id"]).memory_id or discovery.project_id(repo)
    assert ident is not None
    assert no_auto_push.calls == [
        (meta.resolve(), backup.BACKUP_REMOTE, backup.project_branch(ident))
    ]

    no_auto_push.calls.clear()
    again = client.put(base, json={"git": {"merge": "no-ff"}})

    assert again.status_code == 200
    assert (
        subprocess.run(
            ["git", "-C", str(meta), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        == after
    )
    assert no_auto_push.calls == []


def test_a_hand_made_memory_reaches_the_backup_with_its_name_and_is_importable(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    _, settings, _, _ = stack
    remote = bare_backup(tmp_path)
    tomlfile.update(
        settings.config_dir,
        settings.config_dir / "config.toml",
        {"memory": {"backup": str(remote)}},
    )
    folder = git_repo(tmp_path / "work" / "demo")
    meta = folder / ".chassis"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "project.md").write_text("Hand-made vision.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(meta), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(meta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(meta), "commit", "-qm", "hand-made"], check=True)

    response = client.post("/api/projects", json={"trusted": True, "path": str(folder)})

    assert response.status_code == 201
    ident = discovery.project_id(folder)
    assert ident is not None
    branch = backup.project_branch(ident)
    subprocess.run(
        ["git", "-C", str(meta), "push", "-q", str(remote), f"HEAD:refs/heads/{branch}"],
        check=True,
    )
    rows = backup.list_backups(str(remote))
    assert next(row for row in rows if row["branch"] == branch)["name"] == "demo"

    other = git_repo(tmp_path / "work" / "other")
    init_project(other, new_repo=True)
    assert backup.import_branch(str(remote), branch, other / ".chassis", False) == ident
    assert (other / ".chassis" / "memory" / "project.md").read_text(
        encoding="utf-8"
    ) == "Hand-made vision.\n"


def test_relocate_refuses_a_folder_that_is_another_project(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    one = git_repo(tmp_path / "one" / "shop")
    init_project(one, new_repo=True)
    two = git_repo(tmp_path / "two" / "other")
    init_project(two, new_repo=True)
    entry = registry.add(one)

    response = client.patch(f"/api/projects/{entry.id}", json={"path": str(two)})

    assert response.status_code == 400
    assert response.json()["detail"] == f"this folder is another project: {display_name(two)}"
    assert registry.get(entry.id).path == one.resolve()


def test_a_moved_folder_is_the_same_project_by_its_id(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    root = git_repo(tmp_path / "old" / "shop")
    init_project(root, new_repo=True)
    ident = discovery.project_id(root)
    assert ident is not None
    entry = registry.add(root)
    moved = tmp_path / "new" / "shop"
    moved.parent.mkdir()
    root.rename(moved)

    plan = client.post("/api/projects/init-plan", json={"path": str(moved)}).json()
    # Planning never writes: the entry still points at the folder that is gone...
    assert plan["already_registered"] is None
    assert plan["copy_of"] is None
    assert registry.get(entry.id).path == root.resolve()
    # ...and only adding the folder points it at the new path.
    card = client.post("/api/projects", json={"trusted": True, "path": str(moved)}).json()
    assert card["id"] == entry.id and card["path"] == str(moved.resolve())
    assert registry.get(entry.id).memory_id == ident
    assert [p.id for p in registry.list()] == [entry.id]  # updated, never duplicated


def test_a_copied_folder_is_a_new_project_with_its_own_id_and_no_sessions(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    root = git_repo(tmp_path / "work" / "shop")
    init_project(root, new_repo=True)
    original = registry.add(root)
    sessions = root / ".chassis" / "history" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "2026-12-02-s1.md").write_text("x", encoding="utf-8", newline="\n")
    before = registry.path.read_text(encoding="utf-8")
    original_conf = (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    copy = tmp_path / "work" / "shop-copy"
    shutil.copytree(root, copy)

    # The check says it is a copy and writes nothing, in the registry or in the folder.
    plan = client.post("/api/projects/init-plan", json={"path": str(copy)}).json()
    assert plan["copy_of"] == {"id": original.id, "name": "shop"}
    assert plan["already_registered"] is None
    assert registry.path.read_text(encoding="utf-8") == before
    assert (copy / ".chassis" / "chassis.toml").read_text(encoding="utf-8") == original_conf
    assert discovery.project_id(copy) == discovery.project_id(root)

    # A name of its own and the person's yes are required before anything is written.
    taken = client.post(
        "/api/projects",
        json={"trusted": True, "path": str(copy), "name": "shop", "copy_confirmed": True},
    )
    assert taken.status_code == 400
    unconfirmed = client.post(
        "/api/projects", json={"trusted": True, "path": str(copy), "name": "shop-copy"}
    )
    assert unconfirmed.status_code == 400
    assert registry.path.read_text(encoding="utf-8") == before
    assert discovery.project_id(copy) == discovery.project_id(root)

    card = client.post(
        "/api/projects",
        json={"trusted": True, "path": str(copy), "name": "shop-copy", "copy_confirmed": True},
    ).json()

    assert card["name"] == "shop-copy" and card["id"] != original.id
    # The registry entry keeps its slug id; the memory id is a fresh uuid, as init gives one.
    assert card["id"] == project_id("shop-copy", copy.resolve())
    conf = tomlfile.read(copy / ".chassis" / "chassis.toml")
    assert conf["name"] == "shop-copy"
    copy_id = conf["project"]["id"]
    assert uuid.UUID(copy_id)  # a valid new uuid, never the original's slug id
    assert copy_id != discovery.project_id(root)
    assert registry.get(card["id"]).memory_id == copy_id
    assert list((copy / ".chassis" / "history" / "sessions").iterdir()) == []
    assert (copy / ".chassis" / "memory").is_dir()  # notes and context stay
    # The original project is untouched and still points at its own folder.
    assert registry.get(original.id).path == root.resolve()
    assert (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8") == original_conf
    assert [p.id for p in registry.list()] == [original.id, card["id"]]


def test_an_old_registry_entry_keeps_its_id_and_reads_the_project_id_from_its_folder(
    stack,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    root = git_repo(tmp_path / "p" / "shop")
    init_project(root, new_repo=True)
    ident = discovery.project_id(root)
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text(
        f'[[projects]]\nid = "shop-abcdef"\nname = "shop"\npath = \'{root}\'\n',
        encoding="utf-8",
        newline="\n",
    )

    entry = registry.list()[0]
    assert entry.id == "shop-abcdef" and entry.memory_id is None
    assert memory_id_of(entry) == ident


def test_relocate_keeps_the_id(stack, client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    _, _, registry, _ = stack
    entry = registry.add(make_project(tmp_path, "alpha"))
    moved = make_project(tmp_path / "elsewhere", "alpha")

    response = client.patch(f"/api/projects/{entry.id}", json={"path": str(moved)})

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == entry.id and body["path"] == str(moved.resolve())
    elsewhere = client.patch(f"/api/projects/{entry.id}", json={"path": str(tmp_path)})
    assert elsewhere.status_code == 400


def _transcript(settings, name: str, cwd: Path) -> None:  # noqa: ANN001
    folder = settings.claude_dir / "projects" / name
    folder.mkdir(parents=True)
    (folder / "s.jsonl").write_text(
        json.dumps({"type": "summary"}) + "\n" + json.dumps({"cwd": str(cwd)}) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def test_suggestions_are_other_git_projects(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, settings, registry, _ = stack
    real = tmp_path / "my-odd-dir" / "app"
    (real / ".git").mkdir(parents=True)
    _transcript(settings, "-tmp-whatever", real)
    _transcript(settings, "-gone", tmp_path / "missing")
    plain = tmp_path / "plain"  # exists, but no git in it
    plain.mkdir()
    _transcript(settings, "-plain", plain)
    holder = tmp_path / "holder"  # holds a git repo
    (holder / "api" / ".git").mkdir(parents=True)
    _transcript(settings, "-holder", holder)
    own = settings.state_dir / "projects" / "abc"  # a chassis state folder, even with a repo
    (own / ".git").mkdir(parents=True)
    _transcript(settings, "-own", own)
    temp = tmp_path / "e2e" / ".tmp" / "alpha"
    (temp / ".git").mkdir(parents=True)
    _transcript(settings, "-temp", temp)

    found = client.get("/api/projects/suggestions").json()
    assert sorted(found) == sorted([str(real.resolve()), str(holder.resolve())])
    registry.add(real)  # registered folders are not suggested again
    assert client.get("/api/projects/suggestions").json() == [str(holder.resolve())]


def test_the_dialog_route_asks_for_a_file_when_told(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from chassis.projects import folderdialog

    asked: list[bool] = []

    def choose(*, file: bool = False) -> str:
        asked.append(file)
        return "/x/m.bundle" if file else "/x"

    monkeypatch.setattr(folderdialog, "choose_folder", choose)
    assert client.post("/api/folder-dialog", json={}).json() == {"available": True, "path": "/x"}
    reply = client.post("/api/folder-dialog", json={"file": True}).json()
    assert reply == {"available": True, "path": "/x/m.bundle"} and asked == [False, True]


def test_the_project_root_opens_in_the_file_manager_or_in_the_editor(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, registry, _ = stack
    root = git_repo(tmp_path / "open" / "shop")
    init_project(root, new_repo=True)
    entry = registry.add(root)
    calls: list[tuple[str, Path, str | None]] = []

    def open_folder(target: Path) -> None:
        calls.append(("folder", target, None))

    def open_editor(target: Path, command: str) -> str:
        calls.append(("editor", target, command))
        return "/usr/bin/code"

    monkeypatch.setattr(window, "open_target", open_folder)
    monkeypatch.setattr(window, "open_in_editor", open_editor)

    assert client.post(f"/api/p/{entry.id}/open", json={"target": "folder"}).json() == {
        "opened": "folder"
    }
    assert calls[-1] == ("folder", root.resolve(), None)
    body = client.post(f"/api/p/{entry.id}/open", json={"target": "editor"}).json()
    assert body == {"opened": "editor", "command": "/usr/bin/code"}
    assert calls[-1] == ("editor", root.resolve(), "")  # no editor set: the first on PATH

    def refuse(_target: Path, _command: str) -> str:
        raise window.EditorNotFound("no editor found")

    monkeypatch.setattr(window, "open_in_editor", refuse)
    refused = client.post(f"/api/p/{entry.id}/open", json={"target": "editor"})
    assert refused.status_code == 400
    # Only the root opens: a path is not part of the request at all.
    assert client.post(f"/api/p/{entry.id}/open", json={"target": "elsewhere"}).status_code == 422


def test_a_saved_project_row_opens_its_folder_in_its_editor(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a saved row opens, only with its editor: no command in the request."""
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    (root / "src").mkdir()
    entry = registry.add(root)
    base = f"/api/p/{entry.id}"
    assert (
        client.put(
            f"{base}/project-settings",
            json={"editors": [{"path": ".", "editor": "code"}, {"path": "src", "editor": "zed"}]},
        ).status_code
        == 200
    )
    calls: list[tuple[Path, str]] = []

    def open_editor(target: Path, command: str) -> str:
        calls.append((target, command))
        return "/usr/bin/code"

    monkeypatch.setattr(window, "open_in_editor", open_editor)

    assert client.post(f"{base}/project/open-editor", json={"path": "src"}).json() == {
        "opened": "editor",
        "command": "/usr/bin/code",
    }
    assert calls == [((root / "src").resolve(), "zed")]

    outside = client.post(f"{base}/project/open-editor", json={"path": "../x"})
    assert outside.status_code == 400
    assert outside.json()["detail"]["code"] == "editor_path_invalid"
    # A folder that exists but is not a saved row opens nothing.
    (root / "lib").mkdir()
    assert client.post(f"{base}/project/open-editor", json={"path": "lib"}).status_code == 400


def test_app_settings_roundtrip_writes_config_toml(client: TestClient) -> None:
    assert client.get("/api/app-settings").json()["language"] is None
    saved = client.put(
        "/api/app-settings",
        json={"language": "it", "user_name": "Ada", "editor": "no-such-editor-xyz"},
    ).json()
    assert (saved["language"], saved["user_name"]) == ("it", "Ada")
    assert (
        saved["memory"] == {"remote": "", "push": "manual", "backup": "", "backup_dir": ""}
        and saved["defaults_git"] == {}
    )
    # The editor command is kept, and the resolved one is what is really on PATH.
    assert saved["editor"] == {"command": "no-such-editor-xyz", "resolved": None}
    assert client.get("/api/me").json() == {"name": "Ada"}
    text = (userdirs.config_dir() / "config.toml").read_text(encoding="utf-8")
    assert 'name = "Ada"' in text and 'language = "it"' in text
    # The default editor rides with the user memory, under "Tools and accounts".
    assert "editor" not in text
    profile = (userdirs.user_memory_dir() / "profile.md").read_text(encoding="utf-8")
    assert "- Editor: no-such-editor-xyz [stated]" in profile
    tools = profile.split("## Tools and accounts", 1)[1]
    assert "- Editor: no-such-editor-xyz [stated]" in tools.split("## ", 1)[0]


def test_the_editors_are_detected_at_the_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The picker asks for the editors now, not the copy the app settings carry."""
    found = [
        {"command": "/usr/bin/gedit", "label": "gedit", "icon": "data:image/png;base64,AA=="},
        {"command": "/usr/bin/zed", "label": "Zed", "icon": ""},
    ]
    calls: list[int] = []

    def detect() -> list[dict[str, str]]:
        calls.append(1)
        return found

    monkeypatch.setattr(userdirs, "detect_editors", detect)

    assert client.get("/api/editors").json() == found
    assert calls == [1]


def test_the_user_memory_is_created_by_the_memory_step_and_holds_name_language_theme(
    client: TestClient,
) -> None:
    user = userdirs.user_memory_dir()
    client.put("/api/app-settings", json={"language": "it", "user_name": "Ada", "theme": "dark"})
    assert not user.exists()  # nothing creates it before the memory step
    assert client.get("/api/app-settings").json()["identity"] == {
        "name": None,
        "language": None,
        "theme": None,
    }

    client.put(
        "/api/app-settings", json={"memory": {"backup": ""}}
    )  # the memory step, from scratch
    assert (user / "profile.md").is_file()
    commits = git_count(user)

    saved = client.put(
        "/api/app-settings", json={"language": "it", "user_name": "Ada", "theme": "dark"}
    ).json()
    profile = (user / "profile.md").read_text(encoding="utf-8")
    assert "- Name: Ada [stated]" in profile
    assert "- Interface language: it [stated]" in profile
    assert "- Interface theme: dark [stated]" in profile
    assert saved["identity"] == {"name": "Ada", "language": "it", "theme": "dark"}
    assert git_count(user) == commits + 1  # one commit for the three
    text = (userdirs.config_dir() / "config.toml").read_text(encoding="utf-8")
    assert 'name = "Ada"' in text and 'language = "it"' in text  # config stays the runtime source

    client.put("/api/app-settings", json={"user_name": "Grace"})  # Settings > Profile
    assert "- Name: Grace [stated]" in (user / "profile.md").read_text(encoding="utf-8")
    assert client.get("/api/app-settings").json()["identity"]["name"] == "Grace"
    assert client.put("/api/app-settings", json={"theme": "pink"}).status_code == 400


def git_count(path: Path) -> int:
    out = subprocess.run(
        ["git", "-C", str(path), "rev-list", "--count", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(out.stdout)


def test_onboarding_is_over_by_its_flag_and_the_flag_is_written(client: TestClient) -> None:
    assert client.get("/api/app-settings").json()["onboarded"] is False  # a clean home
    client.put("/api/app-settings", json={"onboarded": True})
    assert client.get("/api/app-settings").json()["onboarded"] is True
    text = (userdirs.config_dir() / "config.toml").read_text(encoding="utf-8")
    assert "onboarded = true" in text


def test_onboarded_rule_for_existing_installs() -> None:
    assert userdirs.onboarded({"user": {"name": "Ada"}}, connections=1) is True
    assert userdirs.onboarded({"user": {"name": "Ada"}}, connections=0) is False
    assert userdirs.onboarded({}, connections=3) is False
    assert userdirs.onboarded({"user": {"onboarded": True}}) is True
    # in progress: the flag written at the first step wins over the name and the connection
    assert userdirs.onboarded({"user": {"name": "Ada", "onboarded": False}}, connections=2) is False


def test_app_settings_say_what_the_extraction_resolves_to(client: TestClient) -> None:
    extraction = client.get("/api/app-settings").json()["extraction"]
    assert extraction["connection"] == "" and "resolved" in extraction
    # nothing usable in the test catalog is also an answer: null, not an error
    assert extraction["resolved"] is None or set(extraction["resolved"]) == {
        "connection", "model", "effort",
    }  # fmt: skip


def test_events_snapshot_lists_every_project(
    stack,
    client: TestClient,
    tmp_path: Path,
    monkeypatch,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    a = registry.add(make_project(tmp_path, "alpha"))
    monkeypatch.setattr(server_mod, "EVENTS_INTERVAL_S", 0.05)
    with client.stream("GET", "/api/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = []
        for line in response.iter_lines():
            lines.append(line)
            if line.startswith("data:"):
                break
    assert lines[0] == "event: projects"
    snapshot = json.loads(lines[1].removeprefix("data: "))["projects"][a.id]
    assert snapshot["running"] == 0 and snapshot["needs_you"] == 0
    assert snapshot["runs"]  # the run digest the UI refetches on


def test_events_stream_ends_when_the_server_stops(
    stack,
    client: TestClient,
    monkeypatch,  # noqa: ANN001
) -> None:
    app = stack[0]
    stopping = {"now": False}
    app.state.is_stopping = lambda: stopping["now"]
    monkeypatch.setattr(server_mod, "EVENTS_INTERVAL_S", 0.05)
    monkeypatch.setattr(server_mod, "EVENTS_POLL_S", 0.01)
    with client.stream("GET", "/api/events") as response:
        lines = response.iter_lines()
        for line in lines:
            if line.startswith("data:"):
                break
        stopping["now"] = True
        assert list(lines) is not None  # the iterator finishes instead of blocking


def waiting_session(root: Path, run_id: str = "20261024-100000-S-001") -> None:
    from chassis.core.discovery import state_dir_for

    runs = state_dir_for(root, root / ".chassis") / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_id": run_id, "task": "work", "kind": "session", "role": "reasoning",
        "connection": "claude-pro", "model": "sonnet", "cwd": str(root),
        "status": "waiting_approval", "started_at": "2026-10-24T10:00:00+00:00",
        "ended_at": None, "pid": None, "tmux": None, "branch": None, "parent": None,
    }  # fmt: skip
    (runs / f"{run_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8", newline="\n")


def test_a_session_waiting_in_project_b_is_visible_from_project_a(
    stack,
    client: TestClient,
    tmp_path: Path,
    monkeypatch,  # noqa: ANN001
) -> None:
    _, _, registry, hub = stack
    a = registry.add(make_project(tmp_path, "alpha"))
    b = registry.add(make_project(tmp_path, "beta"))
    hub.runtime(b.id)  # a running server has the project loaded; sessions then stay as written
    waiting_session(tmp_path / "beta")

    cards = {c["id"]: c for c in client.get("/api/projects").json()}
    assert cards[b.id]["needs_you"] == 1 and cards[a.id]["needs_you"] == 0
    assert cards[b.id]["last_activity"] == "2026-10-24T10:00:00+00:00"

    monkeypatch.setattr(server_mod, "EVENTS_INTERVAL_S", 0.05)
    with client.stream("GET", "/api/events") as response:
        data = next(line for line in response.iter_lines() if line.startswith("data:"))
    projects = json.loads(data.removeprefix("data: "))["projects"]
    assert projects[b.id]["needs_you"] == 1 and projects[a.id]["needs_you"] == 0
    # project A's own run list stays empty: the runs belong to their project
    assert client.get(f"/api/p/{a.id}/runs").json() == []
    assert [r["run_id"] for r in client.get(f"/api/p/{b.id}/runs").json()] == [
        "20261024-100000-S-001"
    ]


def test_concurrent_requests_build_a_project_once(
    stack,
    tmp_path: Path,
    monkeypatch,  # noqa: ANN001
) -> None:
    import threading

    from chassis.projects import hub as hub_mod

    _, _, registry, hub = stack
    entry = registry.add(make_project(tmp_path, "alpha"))
    built: list[object] = []
    real = hub_mod.create_project_app

    def slow_build(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        time.sleep(0.1)  # widen the race window
        built.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(hub_mod, "create_project_app", slow_build)
    results: list[object] = []
    barrier = threading.Barrier(8)

    def call() -> None:
        barrier.wait()
        results.append(hub.runtime(entry.id))

    threads = [threading.Thread(target=call) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(built) == 1
    assert len(results) == 8 and all(r is results[0] for r in results)


@pytest.mark.parametrize("path", ["//evil.example/x", "/\\evil.example", "///evil.example"])
def test_code_redirect_never_leaves_the_host(stack, path: str) -> None:  # noqa: ANN001
    from starlette.types import Message

    codes = CodeStore(stack[1].state_dir)
    code = codes.issue()
    sent: list[Message] = []

    async def run() -> None:
        scope = {
            "type": "http", "method": "GET", "path": path, "raw_path": path.encode(),
            "query_string": f"code={code}&x=1".encode(),
            "headers": [(b"host", f"127.0.0.1:{PORT}".encode())],
        }  # fmt: skip

        async def receive() -> Message:
            return {"type": "http.request"}

        async def send(message: Message) -> None:
            sent.append(message)

        await stack[0](scope, receive, send)

    import asyncio

    asyncio.run(run())

    start = sent[0]
    assert start["status"] == 303
    location = dict(start["headers"])[b"location"].decode()
    assert location == "/?x=1"


# -- user memory over HTTP ---------------------------------------------------------------


@pytest.fixture()
def user_mem(stack, client: TestClient) -> UserMemory:  # noqa: ANN001
    memory = UserMemory(stack[1].config_dir / "memory", stack[1].state_dir)
    memory.ensure()
    return memory


def test_user_memory_is_listed_read_and_edited_directly_by_the_user(
    user_mem: UserMemory, client: TestClient
) -> None:
    listing = client.get("/api/user-memory").json()
    assert listing["exists"] and {f["path"] for f in listing["files"]} == {
        "profile.md", "preferences.md",
    }  # fmt: skip
    assert all(f["scope"] == "user" for f in listing["files"])
    assert listing["sync"]["remote"] == "" and listing["pending"] == 0

    file = client.get("/api/user-memory/file", params={"path": "profile.md"}).json()
    assert "## Identity" in file["body"] and file["scope"] == "user"
    edited = file["body"].replace("## Identity\n", "## Identity\n- Ada [stated]\n")
    text = f"---\nname: profile\ntype: user\ndescription: d\nupdated: 2026-10-24\n---\n{edited}"
    saved = client.put(
        "/api/user-memory/file",
        json={"path": "profile.md", "content": text, "version": file["version"]},
    )
    assert saved.status_code == 200 and saved.json()["committed"] is True
    stale = client.put(
        "/api/user-memory/file",
        json={"path": "profile.md", "content": text, "version": file["version"]},
    )
    assert stale.status_code == 409
    broken = client.put(
        "/api/user-memory/file",
        json={"path": "profile.md", "content": "no sections\n", "version": saved.json()["version"]},
    )
    assert broken.status_code == 400 and broken.json()["detail"]["error"] == "rejected:schema"


def test_history_and_undo_act_on_the_user_repo(user_mem: UserMemory, client: TestClient) -> None:
    version = user_mem.store.read("profile.md")["version"]
    user_mem.store.append("profile.md", "- one [stated]", version)

    history = client.get("/api/user-memory/history").json()
    assert history[0]["subject"] == "memory[user]: append profile.md" and history[0]["undoable"]
    undone = client.post(f"/api/user-memory/history/{history[0]['sha']}/undo")
    assert undone.status_code == 201
    assert "- one" not in (user_mem.directory / "profile.md").read_text(encoding="utf-8")


def test_a_trusted_session_user_write_is_undone_over_http(
    user_mem: UserMemory, client: TestClient, tmp_path: Path
) -> None:
    """What a Trusted session applied at once is undone in History like any write."""
    meta = tmp_path / "p-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-server-trust1"\n', encoding="utf-8", newline="\n"
    )
    version = user_mem.store.read("profile.md")["version"]
    ctx = merge(
        memory_context(
            meta,
            tmp_path / "staging.sqlite",
            None,
            user_mem,
            session_id="S-1",
            kind="worker",
            provider="c",
        ),
        trusted=lambda: True,
    )

    out = Tools(ctx).mem_append("profile.md", "- from a session [stated]", version, "user")

    assert out["status"] == "applied"
    history = client.get("/api/user-memory/history").json()
    assert history[0]["session"] == "S-1"
    undone = client.post(f"/api/user-memory/history/{history[0]['sha']}/undo")
    assert undone.status_code == 201
    assert "- from a session" not in (user_mem.directory / "profile.md").read_text(encoding="utf-8")


def test_proposals_are_confirmed_or_rejected_over_http_and_counted_in_events(
    user_mem: UserMemory,
    client: TestClient,
    monkeypatch,  # noqa: ANN001
) -> None:
    version = user_mem.store.read("profile.md")["version"]
    first = user_mem.propose("append", "profile.md", {"line": "- a [stated]"}, version)["id"]
    second = user_mem.propose("append", "profile.md", {"line": "- b [stated]"}, version)["id"]

    pending = client.get("/api/user-memory/proposals").json()
    assert [p["id"] for p in pending] == [second, first]
    assert pending[0]["before_text"] != pending[0]["after_text"]  # the diff the UI shows
    assert client.get("/api/user-memory").json()["pending"] == 2

    monkeypatch.setattr(server_mod, "EVENTS_INTERVAL_S", 0.05)
    with client.stream("GET", "/api/events") as response:
        data = next(line for line in response.iter_lines() if line.startswith("data:"))
    assert json.loads(data.removeprefix("data: "))["user_proposals"] == 2

    assert client.post(f"/api/user-memory/proposals/{first}/confirm").status_code == 200
    assert "- a [stated]" in (user_mem.directory / "profile.md").read_text(encoding="utf-8")
    stale = client.post(f"/api/user-memory/proposals/{second}/confirm")
    assert stale.status_code == 409 and stale.json()["detail"]["error"] == "stale"
    assert client.post(f"/api/user-memory/proposals/{second}/reject").status_code == 404
    assert client.get("/api/user-memory/proposals").json() == []


def test_sync_status_and_push_over_http(
    stack,
    user_mem: UserMemory,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    entry = registry.add(make_project(tmp_path, "alpha"))
    subprocess.run(["git", "-C", str(tmp_path / "alpha" / ".chassis"), "init", "-q"], check=True)
    remote = tmp_path / "user.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)

    prefs = {"memory": {"remote": str(remote), "push": "on-stop"}}
    saved = client.put("/api/app-settings", json=prefs)
    assert saved.json()["memory"] == {
        "remote": str(remote),
        "push": "on-stop",
        "backup": "",
        "backup_dir": "",
    }

    overview = client.get("/api/memory-sync").json()
    assert overview["user"]["remote"] == str(remote) and overview["user"]["unpushed"] == 1
    assert overview["push"] == "on-stop" and overview["projects"][entry.id]["remote"] == ""
    assert overview["backup"] == ""
    client.put("/api/app-settings", json={"memory": {**prefs["memory"], "backup": "git@x:b.git"}})
    assert client.get("/api/memory-sync").json()["backup"] == "git@x:b.git"
    client.put("/api/app-settings", json=prefs)

    assert client.post("/api/memory-sync/push", json={"target": "user"}).json()["ok"] is True
    assert client.get("/api/memory-sync").json()["user"]["unpushed"] == 0
    nothing = client.post("/api/memory-sync/push", json={"target": entry.id}).json()
    assert nothing == {"ok": False, "error": "no remote"}
    assert client.post("/api/memory-sync/push", json={"target": "nope-000000"}).status_code == 404

    # Fetch the remote and count both directions (nothing to receive here)
    fetched = client.post("/api/memory-sync/fetch", json={"target": "user"}).json()
    assert fetched == {"ok": True, "error": None, "ahead": 0, "behind": 0}
    no_remote = client.post("/api/memory-sync/fetch", json={"target": entry.id}).json()
    assert no_remote["ok"] is False and no_remote["error"] == "no remote"
    assert client.post("/api/memory-sync/fetch", json={"target": "nope-000000"}).status_code == 404


def test_a_mounted_project_gets_the_current_built_in_instructions(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """A project whose instructions.md came from an older chassis gets the new text."""
    _, _, registry, _ = stack
    root = make_project(tmp_path, "beta")
    generated = root / ".chassis" / "instructions.md"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_text("written by an older chassis\n", encoding="utf-8")
    entry = registry.add(root)

    assert client.get(f"/api/p/{entry.id}/project-settings").status_code == 200
    text = generated.read_text(encoding="utf-8")
    assert "older chassis" not in text and "report_done" in text


def test_project_settings_are_written_and_the_instructions_regenerated(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    entry = registry.add(root)
    base = f"/api/p/{entry.id}/project-settings"
    assert client.get(base).json() == {
        "git": {},
        "checks": [],
        "channels": {"loop_limit": 20},
        # The first row is the root with the machine default, written out.
        "editors": [{"path": ".", "editor": ""}],
        # A registered entry is Restricted until the person trusts it.
        "trusted": False,
        "checks_accepted": False,
    }

    body = {"git": {"merge": "no-ff", "push": "never"}, "checks": [{"repo": "api", "cmd": "make"}]}
    saved = client.put(base, json=body)
    assert saved.status_code == 200 and saved.json()["git"]["merge"] == "no-ff"
    toml = (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert 'name = "alpha"' in toml and 'merge = "no-ff"' in toml and 'cmd = "make"' in toml
    generated = (root / ".chassis" / "instructions.md").read_text(encoding="utf-8")
    assert "Merge: merge with `--no-ff`." in generated and "Push: never." in generated
    assert "Done = `api`: `make`." in generated

    assert client.put(base, json={"git": {"merge": "rebase"}}).status_code == 400
    assert client.put(base, json={"checks": [{"repo": "../x", "cmd": "y"}]}).status_code == 400
    cleared = client.put(base, json={"git": {}, "checks": []}).json()
    assert cleared == {
        "git": {},
        "checks": [],
        "channels": {"loop_limit": 20},
        "editors": [{"path": ".", "editor": ""}],
        "trusted": False,
        "checks_accepted": False,
    }
    assert "[git]" not in (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")

    # the loop limit is global now: it goes to config.toml, never to the project's file
    limited = client.put(base, json={"loop_limit": 5})
    assert limited.status_code == 200
    assert limited.json()["channels"] == {"loop_limit": 5}
    project_toml = (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert "loop_limit" not in project_toml
    from chassis.core import userdirs

    config = (userdirs.config_dir() / userdirs.CONFIG_FILE).read_text(encoding="utf-8")
    assert "loop_limit = 5" in config
    assert client.put(base, json={"loop_limit": 0}).status_code == 400

    # The editors are this machine's: the registry holds them, the project's memory not.
    saved_rows = client.put(base, json={"editors": [{"path": ".", "editor": "code"}]}).json()[
        "editors"
    ]
    assert saved_rows == [{"path": ".", "editor": "code"}]
    assert "editor" not in project_toml
    assert "editor" not in (root / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert registry.get(entry.id).editors[0].editor == "code"
    assert 'editors = [{ path = ".", editor = "code" }]' in registry.path.read_text(
        encoding="utf-8"
    )
    # A path outside the project is refused with the code the frontend translates.
    outside = client.put(base, json={"editors": [{"path": "../x", "editor": "code"}]})
    assert outside.status_code == 400
    assert outside.json()["detail"]["code"] == "editor_path_invalid"
    # None at all is a choice too: the card then shows no editor buttons.
    assert client.put(base, json={"editors": []}).json()["editors"] == []


def test_the_project_colour_in_the_card_is_never_cached(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """The badge colour is a small read, so the next GET /api/projects has it.

    The other card facts (top todo, dirty git) are cached for a few seconds; the colour used to
    be cached with them, which is why the tab strip kept the old colour after a save.
    """
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    entry = registry.add(root)
    assert client.get("/api/projects").json()[0]["color"] is None

    saved = client.put(
        f"/api/p/{entry.id}/settings",
        json={"appearance": {"project_color": "#12ab34"}},
    )
    assert saved.status_code == 200, saved.text
    # immediately after: no wait for a cache
    assert client.get("/api/projects").json()[0]["color"] == "#12ab34"


def test_the_instructions_stay_english_whatever_the_ui_language(
    stack,
    client: TestClient,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    registry.add(root)
    client.put("/api/app-settings", json={"language": "it"})
    assert "Write memory only through" in (root / ".chassis" / "instructions.md").read_text(
        encoding="utf-8"
    )
    assert client.put("/api/app-settings", json={"language": "fr"}).status_code == 400


def test_init_plan_suggests_checks_and_offers_the_defaults(
    client: TestClient, tmp_path: Path
) -> None:
    repo = git_repo(tmp_path / "work" / "shop")
    (repo / "pyproject.toml").write_text(
        '[tool.ruff]\n[dependency-groups]\ndev=["pytest"]\n', encoding="utf-8", newline="\n"
    )
    client.put("/api/app-settings", json={"defaults_git": {"merge": "squash"}})

    plan = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()

    assert plan["needs_conventions"] is True and plan["defaults_git"] == {"merge": "squash"}
    cmd = "uv run ruff check . && uv run pytest -q"
    assert plan["suggested_checks"] == [{"repo": ".", "cmd": cmd}]
    git = {"branch_pattern": "feat/{slug}", "merge": "no-ff"}
    created = client.post(
        "/api/projects",
        json={"trusted": True, "path": str(repo), "git": git, "checks": plan["suggested_checks"]},
    )
    assert created.status_code == 201
    toml = (repo / ".chassis" / "chassis.toml").read_text(encoding="utf-8")
    assert 'branch_pattern = "feat/{slug}"' in toml and "ruff check" in toml
    bad = client.post(
        "/api/projects/init-plan", json={"path": str(repo), "git": {"merge": "rebase"}}
    )
    assert bad.status_code == 400


def test_refused_requests_say_why_in_the_log_and_the_answer(
    stack,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog,  # noqa: ANN001
) -> None:
    monkeypatch.setattr(
        init_apply, "TEST_TEMP_DIRS", (*init_apply.TEST_TEMP_DIRS, str(tmp_path.anchor))
    )
    gone = Path(tmp_path.anchor) / "chassis-T090-nothere"
    assert not gone.exists()
    with caplog.at_level("WARNING", logger="chassis.http"):
        response = client.post("/api/projects/init-plan", json={"path": str(gone)})
    assert response.status_code == 400
    detail = response.json()["detail"]
    said = detail["message"]
    assert detail["code"] == "not_a_folder" and detail["params"] == {"path": str(gone)}
    assert "is not a folder" in said and "check the path" in said
    logged = [r.getMessage() for r in caplog.records]
    assert any("init-plan -> 400" in m and "is not a folder" in m for m in logged)

    plain = tmp_path / "plain"
    plain.mkdir()
    detail = client.post("/api/projects/init-plan", json={"path": str(plain)}).json()["detail"]
    assert "holds no git repos" in detail and "git init" in detail
    # a folder with no git is its own answer (409): the page offers "git init here"
    refused = client.post("/api/projects/init-plan", json={"path": str(plain)})
    assert refused.status_code == 409
    planned = client.post("/api/projects/init-plan", json={"path": str(plain), "new_repo": True})
    assert planned.status_code == 200
    assert {"action": "create", "path": ".git", "note": "git init"} in planned.json()["steps"]
    assert not (plain / ".git").exists()
    added = client.post(
        "/api/projects", json={"trusted": True, "path": str(plain), "new_repo": True}
    )
    assert added.status_code == 201 and (plain / ".git").is_dir()


def test_the_snapshot_carries_a_run_digest_that_follows_the_runs(
    stack,
    tmp_path: Path,  # noqa: ANN001
) -> None:
    """The UI refetches /runs only when this digest changes."""
    _, _, registry, hub = stack
    entry = registry.add(make_project(tmp_path, "alpha"))
    assert hub.runs_version(entry) is None  # the project has not been used yet

    hub.activity(entry)
    first = hub.runs_version(entry)
    assert first

    runs = hub.runtime(entry.id).settings.runs_dir
    (runs / "T-1.meta.json").write_text(
        json.dumps(
            {
                "run_id": "T-1",
                "task": "T-1",
                "kind": "worker",
                "connection": "p",
                "model": "m",
                "cwd": str(tmp_path),
                "status": "running",
                "started_at": "2026-10-24T10:00:00+00:00",
                "ended_at": None,
            }
        ),
        encoding="utf-8",
        newline="\n",
    )
    hub.activity(entry)  # refills the stat caches the digest is built from

    assert hub.runs_version(entry) not in (None, first)


def test_one_session_can_be_revoked_without_touching_the_others(stack) -> None:  # noqa: ANN001
    store = SessionStore(stack[1].state_dir)
    keep = store.create()
    throw_away = store.create()

    assert store.revoke(throw_away) is True

    assert store.valid(throw_away) is False
    assert store.valid(keep) is True
    assert store.revoke(throw_away) is False  # already gone
    assert store.revoke(None) is False


def test_memory_backup_api_push_export_list_and_the_restore_offer(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    """Status and push of the backup repository, the download, the list, restore on add."""
    repo = git_repo(tmp_path / "work" / "Shop")
    remote = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    client.put("/api/app-settings", json={"language": "en"})
    entry = client.post("/api/projects", json={"trusted": True, "path": str(repo)}).json()
    assert (
        client.put("/api/app-settings", json={"memory": {"backup": str(remote)}}).status_code == 200
    )
    refused = client.put("/api/app-settings", json={"memory": {"backup": "https://me:pw@h/x.git"}})
    assert refused.status_code == 400 and "pw" not in refused.text

    assert client.post("/api/memory-backup/check", json={"source": str(remote)}).json() == {
        "ok": True
    }
    gone = client.post("/api/memory-backup/check", json={"source": str(tmp_path / "no")})
    assert gone.json() == {"ok": False, "reason": "not_found"}

    key = client.get("/api/memory-backup/ssh-key").json()
    assert set(key) == {"present"} and isinstance(key["present"], bool)

    status = client.get("/api/memory-backup").json()
    assert re.fullmatch(r"[\w.-]+_chassis_mem_\d{8}-\d{4}\.bundle", status["export_name"])
    assert status["backup"] == str(remote) and status["restorable"] == []
    assert [r["branch"] for r in status["stores"]][0] == "user" and len(status["stores"]) == 2
    assert all(r["last_push"] is None for r in status["stores"])

    pushed = client.post("/api/memory-backup/push").json()
    assert [r["ok"] for r in pushed] == [True, True]
    after = client.get("/api/memory-backup").json()
    assert all(r["unpushed"] == 0 and r["last_push"] for r in after["stores"])

    download = client.get("/api/memory-backup/export")
    assert download.status_code == 200 and download.content.startswith(b"# v2 git bundle")
    assert re.search(
        r'filename="[\w.-]+_chassis_mem_\d{8}-\d{4}\.bundle"',
        download.headers["content-disposition"],
    )

    rows = client.post("/api/memory-backup/list", json={"source": str(remote)}).json()
    assert [r["kind"] for r in rows] == ["user", "project"] and rows[1]["name"] == "Shop"
    assert (
        client.post("/api/memory-backup/list", json={"source": "--upload-pack=x"}).status_code
        == 400
    )
    assert (
        client.post("/api/memory-backup/list", json={"source": str(tmp_path / "no")}).status_code
        == 400
    )

    # the user memory has its own content: refused until confirmed, and the answer says why
    user_dir = stack[1].config_dir / "memory"
    (user_dir / "profile.md").write_text("- Mine [stated]\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(user_dir), "commit", "-qam", "mine"], check=True)
    both = [r["branch"] for r in rows]
    listed = client.post("/api/memory-backup/list", json={"source": str(remote)}).json()
    assert next(r for r in listed if r["kind"] == "user")["has_content"] is True
    nope = client.post("/api/memory-backup/restore", json={"source": str(remote), "branches": both})
    assert nope.status_code == 409
    assert nope.json()["detail"]["code"] == "memory_has_content"
    confirmed = client.post(
        "/api/memory-backup/restore",
        json={"source": str(remote), "branches": both, "confirm": True},
    )
    assert confirmed.status_code == 200 and confirmed.json()["user"] is True
    kept = subprocess.run(
        ["git", "-C", str(user_dir), "branch", "--list", "before-import-*"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert kept.startswith("before-import-")
    again = client.post(
        "/api/memory-backup/restore", json={"source": str(remote), "branches": ["user"]}
    )
    assert again.status_code == 200 and again.json()["user"] is True  # same HEAD: a no-op

    # a project removed and its folder emptied: restoring keeps it waiting; adding offers it
    client.delete(f"/api/projects/{entry['id']}")
    subprocess.run(["rm", "-rf", str(repo / ".chassis")], check=True)
    mine = client.post(
        "/api/memory-backup/restore", json={"source": str(remote), "branches": both[1:]}
    )
    assert mine.status_code == 200 and mine.json()["user"] is False
    waiting = client.get("/api/memory-backup").json()["restorable"]
    assert [w["name"] for w in waiting] == ["Shop"]
    plan = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()
    assert "restorable" not in plan and plan["already_registered"] is None
    chosen = f"project/{waiting[0]['id']}"
    added = client.post(
        "/api/projects", json={"trusted": True, "path": str(repo), "restore": chosen}
    )
    assert added.status_code == 201
    assert (repo / ".chassis" / "memory" / "project.md").is_file()
    assert client.get("/api/memory-backup").json()["restorable"] == []
    again = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()
    assert "restorable" not in again
    bad = client.post(
        "/api/projects", json={"trusted": True, "path": str(repo), "restore": "project/nope-123456"}
    )
    assert bad.status_code == 400


def test_the_connections_are_served_at_the_server_level_for_the_onboarding(
    client: TestClient,
) -> None:
    """Before any project exists the onboarding connects an agent: /api/connections and
    /api/harnesses answer without a project in the path."""
    assert isinstance(client.get("/api/connections").json(), list)
    rows = client.get("/api/harnesses").json()
    assert rows and {"id", "label", "installed", "login_hint", "configured"} <= set(rows[0])


def test_a_project_without_an_id_is_listed_but_refused_with_its_reason(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    """The registry says which ids may key a state folder; a missing one refuses
    that project, not the server or the list."""
    _, _, registry, _ = stack
    root = tmp_path / "idless"
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text('name = "idless"\n', encoding="utf-8")
    entry = registry.add(root)
    assert entry.memory_id is None

    cards = client.get("/api/projects")
    assert cards.status_code == 200
    card = {c["id"]: c for c in cards.json()}[entry.id]
    assert card["available"] is False

    refused = client.get(f"/api/p/{entry.id}/api/sessions")
    assert refused.status_code == 409
    assert "no id" in refused.json()["detail"]


# -- trust ------------------------------------------------------


def test_adding_a_project_needs_the_trust_choice(client: TestClient, tmp_path: Path) -> None:
    repo = git_repo(tmp_path / "work" / "app")

    response = client.post("/api/projects", json={"path": str(repo)})

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "TRUST_CHOICE_NEEDED"
    assert client.get("/api/projects").json() == []


def test_the_trust_choice_is_stored_and_can_be_changed(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    _, _, registry, _ = stack
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)

    card = client.post("/api/projects", json={"path": str(repo), "trusted": False}).json()

    assert card["trusted"] is False
    ident = card["id"]
    trusted = client.post(f"/api/projects/{ident}/trust", json={"trusted": True}).json()
    assert trusted["trusted"] is True and registry.get(ident).trusted is True
    restricted = client.post(f"/api/projects/{ident}/trust", json={"trusted": False}).json()
    assert restricted["trusted"] is False
    assert registry.get(ident).checks_accepted is None


def test_trusting_accepts_the_checks_as_they_are(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    from chassis.core import projectconf

    _, _, registry, _ = stack
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)
    card = client.post("/api/projects", json={"path": str(repo), "trusted": False}).json()
    checks = [projectconf.Check(".", "pytest")]
    projectconf.write(repo, repo / ".chassis", checks=checks)

    client.post(f"/api/projects/{card['id']}/trust", json={"trusted": True})

    assert registry.get(card["id"]).checks_accepted == projectconf.checks_hash(checks)


def test_a_restricted_project_cannot_accept_its_checks(client: TestClient, tmp_path: Path) -> None:
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)
    card = client.post("/api/projects", json={"path": str(repo), "trusted": False}).json()

    response = client.post(f"/api/projects/{card['id']}/checks/accept")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PROJECT_RESTRICTED"


def test_the_plan_lists_what_a_folder_would_trust(client: TestClient, tmp_path: Path) -> None:
    repo = git_repo(tmp_path / "work" / "app")
    (repo / ".mcp.json").write_text("{}", encoding="utf-8")
    (repo / ".codex").mkdir()
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text("{}", encoding="utf-8")

    plan = client.post("/api/projects/init-plan", json={"path": str(repo)}).json()

    items = plan["trust_items"]
    assert {"kind": "file", "path": ".mcp.json"} in items
    assert {"kind": "file", "path": ".codex"} in items
    assert {"kind": "file", "path": ".claude/settings.json"} in items


def test_saving_checks_in_settings_accepts_them_when_trusted(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    from chassis.core import projectconf

    _, _, registry, _ = stack
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)
    card = client.post("/api/projects", json={"path": str(repo), "trusted": True}).json()
    body = {"checks": [{"repo": ".", "cmd": "pytest"}]}

    saved = client.put(f"/api/p/{card['id']}/project-settings", json=body)

    assert saved.status_code == 200
    accepted = registry.get(card["id"]).checks_accepted
    assert accepted == projectconf.checks_hash([projectconf.Check(".", "pytest")])


def test_a_project_whose_chassis_became_a_gitdir_is_unavailable_not_fatal(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    """A pull can turn `.chassis` into a git dir after registration."""
    import asyncio

    from chassis.projects.repository import display_name

    _, _, registry, hub = stack
    broken = git_repo(tmp_path / "work" / "one")
    init_project(broken, new_repo=True)
    other = git_repo(tmp_path / "work" / "two")
    init_project(other, new_repo=True)
    broken_entry = registry.add(broken)
    other_entry = registry.add(other)
    meta = broken / ".chassis"
    safefs.rmtree(meta / ".git")
    (meta / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8", newline="\n")
    (meta / "objects").mkdir()
    (meta / "refs" / "heads").mkdir(parents=True)

    response = client.get("/api/projects")

    assert response.status_code == 200
    cards = {card["id"]: card for card in response.json()}
    assert cards[broken_entry.id]["available"] is False
    assert cards[other_entry.id]["available"] is True
    assert display_name(broken) == broken.name
    asyncio.run(hub.resume_extractions())  # never raises for the broken project


def test_a_refused_project_carries_its_code_on_the_card_and_on_dispatch(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    """ID_CHANGED reaches the card and the 409 body as a code plus parameters."""
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    entry = registry.add(root)
    stored = entry.memory_id
    changed = "cccc-1111-2222-3333-444444444444"
    (root / ".chassis" / "chassis.toml").write_text(
        f'name = "alpha"\n\n[project]\nid = "{changed}"\n', encoding="utf-8", newline="\n"
    )

    response = client.get("/api/projects")

    assert response.status_code == 200
    card = next(item for item in response.json() if item["id"] == entry.id)
    assert card["available"] is False
    assert card["refusal"] == {
        "code": "ID_CHANGED",
        "params": {"pid": changed, "memory_id": stored},
    }
    refused = client.get(f"/api/p/{entry.id}/project-settings")
    assert refused.status_code == 409
    assert refused.json()["code"] == "ID_CHANGED"
    assert refused.json()["params"] == {"pid": changed, "memory_id": stored}


def test_a_project_without_an_id_is_refused_on_its_card(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    _, _, registry, _ = stack
    root = make_project(tmp_path, "alpha")
    entry = registry.add(root)
    (root / ".chassis" / "chassis.toml").write_text('name = "alpha"\n', encoding="utf-8")

    cards = client.get("/api/projects").json()

    card = next(item for item in cards if item["id"] == entry.id)
    assert card["refusal"] == {"code": "NO_ID", "params": {}}


def test_trust_items_endpoint_lists_the_folder(client: TestClient, tmp_path: Path) -> None:
    repo = git_repo(tmp_path / "work" / "app")
    (repo / ".mcp.json").write_text("{}", encoding="utf-8")
    (repo / ".codex").mkdir()
    card = client.post("/api/projects", json={"path": str(repo), "trusted": False}).json()

    items = client.get(f"/api/projects/{card['id']}/trust-items").json()

    assert {"kind": "file", "path": ".mcp.json"} in items
    assert {"kind": "file", "path": ".codex"} in items


def test_adding_a_registered_project_again_keeps_its_trust(
    stack,  # noqa: ANN001
    client: TestClient,
    tmp_path: Path,
) -> None:
    """A folder already in the registry keeps its trust and accepted checks."""
    from chassis.core import projectconf

    _, _, registry, _ = stack
    repo = git_repo(tmp_path / "work" / "app")
    init_project(repo, new_repo=True)
    projectconf.write(repo, repo / ".chassis", checks=[projectconf.Check(".", "pytest")])
    card = client.post("/api/projects", json={"path": str(repo), "trusted": True}).json()
    accepted = registry.get(card["id"]).checks_accepted
    assert card["trusted"] is True and accepted is not None

    again = client.post("/api/projects", json={"path": str(repo)})

    assert again.status_code == 201
    assert again.json()["trusted"] is True
    entry = registry.get(card["id"])
    assert entry.trusted is True and entry.checks_accepted == accepted
