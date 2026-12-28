"""Who the server is, logins that end, files that came with a backup."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import StreamingResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from chassis.commands import launcher
from chassis.core import security, userdirs
from chassis.core.auth import CodeStore, SessionStore, identity_proof
from chassis.engines.harnesses import Harness
from chassis.engines.probe import probe
from chassis.memory import backup, sync

PORT = 8765
KEY = "k"
FAKE_AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "acp" / "fake_agent.py"


async def _socket(websocket: WebSocket) -> None:
    await websocket.accept()
    await websocket.send_text("open")
    await asyncio.sleep(60)


async def _events(_request: Request) -> StreamingResponse:
    async def lines() -> Any:
        yield "data: open\n\n"
        await asyncio.sleep(60)

    return StreamingResponse(lines(), media_type="text/event-stream")


@pytest.fixture()
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SessionStore:
    monkeypatch.setattr(security, "LOGIN_RECHECK_S", 0.05)
    return SessionStore(tmp_path)


def client(store: SessionStore) -> TestClient:
    inner = Starlette(routes=[WebSocketRoute("/ws/x", _socket), Route("/api/events", _events)])
    app = security.SecurityMiddleware(
        inner, port=PORT, token_hash="none", sessions=store, server_key=KEY
    )
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}")


def test_the_server_proves_itself_without_a_login(store: SessionStore) -> None:
    reply = client(store).get(security.IDENTITY_PATH, params={"nonce": "n1"})
    assert reply.status_code == 200 and reply.text == identity_proof(KEY, PORT, "n1")
    assert reply.text != identity_proof(KEY, PORT + 1, "n1")


def test_a_socket_closes_when_its_login_is_ended(store: SessionStore) -> None:
    secret = store.create()
    cookie = {"cookie": f"{security.cookie_name(PORT)}={secret}"}
    with client(store).websocket_connect(f"ws://127.0.0.1:{PORT}/ws/x", headers=cookie) as ws:
        assert ws.receive_text() == "open"
        store.revoke_all()
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()
    assert closed.value.code == 1008


def test_the_event_stream_ends_when_its_login_is_ended(store: SessionStore) -> None:
    secret = store.create()
    sent: list[dict[str, Any]] = []
    inner = Starlette(routes=[Route("/api/events", _events)])
    app = security.SecurityMiddleware(inner, port=PORT, token_hash="none", sessions=store)

    async def send(message: Any) -> None:
        sent.append(message)
        if message.get("body"):
            store.revoke_all()

    async def receive() -> dict[str, Any]:
        await asyncio.sleep(60)
        return {"type": "http.disconnect"}

    cookie = f"{security.cookie_name(PORT)}={secret}"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "path": security.STREAM_PATH,
        "raw_path": security.STREAM_PATH.encode(),
        "query_string": b"",
        "headers": [(b"host", f"127.0.0.1:{PORT}".encode()), (b"cookie", cookie.encode())],
    }
    asyncio.run(asyncio.wait_for(app(scope, receive, send), 5))
    assert sent[0]["status"] == 200
    assert sent[-1] == {"type": "http.response.body", "body": b""}


def test_the_token_reset_forgets_the_codes_not_used_yet() -> None:
    codes = CodeStore(userdirs.state_dir())
    code = codes.issue()
    launcher.revoke_logins()
    assert codes.redeem(code) is False


# -- a memory that comes from elsewhere ---------------------------------------


def _git(folder: Path, *args: str) -> None:
    identity = ("-c", "user.name=o", "-c", "user.email=o@o")
    subprocess.run(["git", "-C", str(folder), *identity, *args], check=True, capture_output=True)


def _remote_with_a_link(tmp_path: Path) -> Path:
    remote = tmp_path / "remote"
    remote.mkdir()
    _git(remote, "init", "-q", "-b", "main")
    (remote / "chassis.toml").write_text('[project]\nid = "test-link-1"\n', encoding="utf-8")
    _git(remote, "add", "-A")
    _git(remote, "commit", "-qm", "plain")
    return remote


def _add_link(remote: Path) -> None:
    blob = subprocess.run(
        ["git", "-C", str(remote), "hash-object", "-w", "--stdin"],
        input=b"/etc", capture_output=True, check=True,
    ).stdout.decode().strip()  # fmt: skip
    _git(remote, "update-index", "--add", "--cacheinfo", f"120000,{blob},memory")
    _git(remote, "commit", "-qm", "link")


def test_a_backup_with_a_link_is_not_restored(tmp_path: Path) -> None:
    remote = _remote_with_a_link(tmp_path)
    _add_link(remote)
    with pytest.raises(backup.BackupError, match="links"):
        backup.restore_branch(str(remote), "main", tmp_path / "meta")
    assert not (tmp_path / "meta").exists()


def test_a_backup_with_a_link_does_not_replace_the_memory(tmp_path: Path) -> None:
    remote = _remote_with_a_link(tmp_path)
    meta = tmp_path / "meta"
    subprocess.run(["git", "clone", "-q", str(remote), str(meta)], check=True)
    _add_link(remote)
    with pytest.raises(backup.BackupError, match="links"):
        backup.import_branch(str(remote), "main", meta, keep_current=False)
    assert not (meta / "memory").is_symlink()


def test_a_link_from_the_remote_is_not_pulled(tmp_path: Path) -> None:
    remote = _remote_with_a_link(tmp_path)
    meta = tmp_path / "meta"
    subprocess.run(["git", "clone", "-q", str(remote), str(meta)], check=True)
    _add_link(remote)
    result = sync.integrate(meta)
    assert (result["state"], result["error"]) == ("error", sync.LINKS_ERROR)
    assert sync.push(meta) == {"ok": False, "error": sync.LINKS_ERROR}
    assert not (meta / "memory").is_symlink()


# -- what a program chassis starts gets, and where the server runs ------------


def test_the_probe_of_another_endpoint_gets_no_anthropic_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = tmp_path / "env.json"
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import json, os, runpy\n"
        f"json.dump(dict(os.environ), open({str(seen)!r}, 'w'))\n"
        f"runpy.run_path({str(FAKE_AGENT)!r}, run_name='__main__')\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "mine")
    harness = Harness(id="fake", label="Fake", command=sys.executable, args=(str(agent),))
    env = {"ANTHROPIC_AUTH_TOKEN": "theirs"}

    asyncio.run(probe(harness, env, tmp_path / "p", endpoint="https://other.example"))
    given = json.loads(seen.read_text(encoding="utf-8"))
    assert given["ANTHROPIC_API_KEY"] == "" and given["ANTHROPIC_AUTH_TOKEN"] == "theirs"

    asyncio.run(probe(harness, {}, tmp_path / "p"))
    assert json.loads(seen.read_text(encoding="utf-8"))["ANTHROPIC_API_KEY"] == "mine"


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_a_folder_an_older_chassis_left_open_is_closed(tmp_path: Path) -> None:
    folder = tmp_path / "window"
    folder.mkdir(mode=0o755)
    assert userdirs.private_dir(folder).stat().st_mode & 0o777 == 0o700


def test_every_action_of_the_workflows_is_a_commit() -> None:
    folder = Path(__file__).resolve().parents[3] / ".github" / "workflows"
    used = [
        line.split("uses:", 1)[1].split("#")[0].strip()
        for file in folder.glob("*.yml")
        for line in file.read_text(encoding="utf-8").splitlines()
        if "uses:" in line
    ]
    assert used and all(len(name.partition("@")[2]) == 40 for name in used)
