"""Secrets in what is stored and logged, limits, answers that are not text."""

from __future__ import annotations

import hashlib
import http.server
import json
import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from chassis.connections import login, probe
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import logs
from chassis.core.config import AppSettings
from chassis.core.redact import redact
from chassis.files import service as files
from chassis.gather import scan
from chassis.init import deinit_project, init_project
from chassis.projects.hub import Hub
from chassis.projects.repository import ProjectRegistry
from chassis.runs.redact import redact_value
from chassis.runs.tool_view import build_view
from chassis.server import create_server_app
from chassis.usage.service import UsageService

PORT = 8765


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("AKIA" + "IOSFODNN7EXAMPLE", "IOSFODNN7"),
        ("ghp_" + "a1" * 18, "a1a1"),
        ("glpat-" + "a1" * 10, "a1a1"),
        ("xoxb-" + "123456789012-abc", "123456789012"),
        ("npm_" + "a1" * 18, "a1a1"),
        ("eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeK", "SflKxwRJSMeK"),
        ("postgres://user:hunter2@db:5432/app", "hunter2"),
        ("redis://:hunter2@db", "hunter2"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----", "MIIE"),
        ("-----BEGIN PRIVATE KEY-----\nMIIE cut", "MIIE"),
        ('{"auth": {"password": "hunter2"}}', "hunter2"),
        ('{"body": "{\\"apiKey\\": \\"hunter2\\"}"}', "hunter2"),
        ("PGPASSWORD=hunter2 psql", "hunter2"),
    ],
)
def test_the_common_shapes_of_a_secret_are_masked(text: str, secret: str) -> None:
    assert secret not in redact(text) and "***" in redact(text)
    assert secret not in logs.mask(text)


@pytest.mark.parametrize(
    "text",
    ["http://localhost:8765/p/x", "max_tokens: 5", '"output_tokens": 42', "see https://a.b/c@d"],
)
def test_ordinary_text_is_not_masked(text: str) -> None:
    assert redact(text) == text


def test_a_field_named_like_a_secret_is_masked() -> None:
    value = {"input": {"client_secret": "x", "accessToken": "y", "tokens": "3", "token": None}}
    assert redact_value(value) == {
        "input": {"client_secret": "***", "accessToken": "***", "tokens": "3", "token": None}
    }


def test_a_line_break_cannot_forge_a_log_line() -> None:
    record = logging.LogRecord("chassis.http", logging.INFO, "", 0, 'path="/x\nfake"', (), None)
    line = logs.LineFormatter().format(record)
    assert "\n" not in line and "/x\\x0afake" in line


# -- answers of other programs ------------------------------------------------


def test_an_answer_that_is_too_large_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class Large(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[" + b" " * 200 + b"]")

        def log_message(self, *_: object) -> None:
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Large)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}/"
    try:
        assert probe._get(url, {}, 5) == (200, [], None)
        monkeypatch.setattr(probe, "MAX_ANSWER", 100)
        assert probe._get(url, {}, 5) == (200, None, "the answer is too large")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_command_that_does_not_print_text_is_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    real = subprocess.run  # replaced: conftest lets the check run only then
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: real(*args, **kwargs))
    code = "import sys; sys.stdout.buffer.write(b'ok \\xff\\xfe')"
    done = login._run((sys.executable, "-c", code))
    assert done is not None and done.stdout.startswith("ok ")


# -- large files --------------------------------------------------------------


def test_a_large_file_is_hashed_whole_and_read_in_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(files, "TEXT_LIMIT", 10)
    data = b"a" * 25
    (tmp_path / "big.txt").write_bytes(data)
    monkeypatch.setattr(Path, "read_bytes", lambda _self: pytest.fail("read whole"))
    shown = files.Files(tmp_path).content("big.txt")
    assert (shown["text"], shown["truncated"], shown["size"]) == ("a" * 10, True, 25)
    assert shown["sha256"] == hashlib.sha256(data).hexdigest()
    source = scan._source("root", tmp_path, tmp_path / "big.txt", "doc")
    assert source is not None and source.size == 25


# -- the endpoint of the agents, the review badge, deinit ---------------------


def test_a_stranger_learns_nothing_from_the_agents_endpoint(tmp_path: Path) -> None:
    settings = AppSettings(port=PORT, claude_dir=tmp_path / "claude", token_hash="none")
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    catalog = ConnectionCatalog(tmp_path / "none.toml")
    usage = UsageService(catalog, statusline_file=settings.statusline_file, store_file=None)
    registry = ProjectRegistry(settings.config_dir / "projects.toml")
    root = tmp_path / "proj"
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text(
        'name = "p"\n\n[project]\nid = "test-stranger-1"\n', encoding="utf-8"
    )
    entry = registry.add(root)
    hub = Hub(settings, registry, catalog, usage)
    client = TestClient(create_server_app(settings, hub), base_url=f"http://127.0.0.1:{PORT}")
    for ident in (entry.id, "nothing-000000"):
        for headers in ({}, {"authorization": "Bearer guess"}):
            reply = client.get(f"/mcp/p/{ident}/", headers=headers)
            assert reply.status_code == 401
            assert reply.json() == {"detail": "missing or invalid session token"}
    assert hub._runtimes == {}
    assert not (root / ".chassis" / "instructions.md").exists()


def test_only_the_id_of_the_adapter_makes_a_guardian_review() -> None:
    update: dict[str, Any] = {
        "toolCallId": "toolu_1",
        "title": "mcp__x__send",
        "rawInput": {"reviewId": "r", "targetItemId": "t", "review": {"status": "approved"}},
    }
    assert "hidden" not in build_view(update, previous=None)
    update["toolCallId"] = "guardian_assessment:1"
    assert build_view(update, previous=None)["hidden"] is True


def test_deinit_says_when_the_whole_file_goes(tmp_path: Path, monkeypatch: Any) -> None:
    from chassis.init import plan as init_plan

    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    root = tmp_path / "proj"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "opencode.json").write_text(json.dumps({"theme": "x"}), encoding="utf-8")
    init_project(root)
    notes = {step.path.name: step.note for step in deinit_project(root, dry_run=True).steps}
    assert "the file goes" in notes[".mcp.json"]
    assert "the file goes" not in notes["opencode.json"]
