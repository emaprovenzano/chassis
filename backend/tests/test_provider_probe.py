"""The probe child is the only thing to see a key.

The child runs as ``chassis provider-probe <action>`` with one JSON request on stdin and prints one
JSON object; these tests drive it in-process, with the network faked, so nothing leaves the machine.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from chassis.connections import keyring_store, probe
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import userdirs

VALUE = "sk-child-only-0123456789"


def fake_get(calls: list[str], status: int = 200, payload: Any = None):
    def get(url: str, headers: dict[str, str], timeout: float):
        calls.append(url)
        if status != 200:
            return status, {"error": {"message": "nope"}}, "nope"
        return 200, payload, None

    return get


def table(tmp_path: Path, secret: str = 'command = "printf %s hush"') -> Path:
    path = tmp_path / "connections.toml"
    path.write_text(
        f"""
[connections.ds]
label = "DeepSeek"
harness = "claude-code"
models = ["m"]
enabled = true
usage = "deepseek-balance"
endpoint = "https://api.deepseek.com/anthropic"
[connections.ds.secret]
{secret}
""",
        encoding="utf-8",
        newline="\n",
    )
    return path


# -- the key stays in the child -------------------------------------------


def test_a_pasted_key_goes_on_stdin_and_never_comes_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The parent hands the key over on stdin and reads only the result JSON."""
    seen: dict[str, Any] = {}

    def fake_run(args, **kwargs):  # noqa: ANN001, ANN003
        seen["args"] = args
        seen["cwd"] = kwargs.get("cwd")
        seen["request"] = json.loads(kwargs["input"])
        return subprocess.CompletedProcess(
            args, 0, stdout='{"ok": true, "listing": true}\n', stderr=""
        )

    monkeypatch.setattr(probe.subprocess, "run", fake_run)
    result = probe.run_probe(
        "models",
        {"base_url": "https://api.example.test/anthropic", "key": "sk-pasted-once"},
    )
    assert result == {"ok": True, "listing": True}
    assert seen["args"] == [sys.executable, "-P", "-m", "chassis", "provider-probe", "models"]
    assert seen["cwd"] == userdirs.neutral_dir()
    assert seen["request"]["key"] == "sk-pasted-once"
    assert seen["request"]["action"] == "models"
    # nothing of the key comes back in the answer
    assert "sk-pasted-once" not in json.dumps(result)


def test_the_child_prints_the_result_on_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    request = io.StringIO(json.dumps({"secret": {"command": "printf %s " + VALUE}}))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdin", request)
    monkeypatch.setattr("sys.stdout", out)
    monkeypatch.setattr(
        probe,
        "_get",
        fake_get([], payload={"data": [{"id": "m-a"}]}),
    )
    assert probe.models({"base_url": "https://api.example.test/anthropic", "key": VALUE}) == {
        "ok": True,
        "listing": True,
        "models": ["m-a"],
        "status": 200,
    }
    assert probe.main("status") == 0
    printed = out.getvalue().strip().splitlines()
    assert json.loads(printed[-1]) == {"ok": True, "case": None, "details": None}
    assert VALUE not in out.getvalue()


# -- the two URL shapes -------------------------------------


def test_the_model_list_falls_back_to_the_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    tried: list[str] = []

    def get(url: str, headers: dict[str, str], timeout: float):
        tried.append(url)
        if url.endswith("/anthropic/v1/models"):
            return 404, {"error": {"message": "not found"}}, "not found"
        return 200, {"data": [{"id": "m-a"}, {"id": "m-b"}]}, None

    monkeypatch.setattr(probe, "_get", get)
    result = probe.models({"base_url": "https://api.deepseek.com/anthropic", "key": VALUE})
    assert tried == [
        "https://api.deepseek.com/anthropic/v1/models",
        "https://api.deepseek.com/v1/models",
    ]
    assert result == {"ok": True, "listing": True, "models": ["m-a", "m-b"], "status": 200}


def test_a_plain_list_is_a_model_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(probe, "_get", fake_get([], payload=[{"id": "m-a"}, {"id": "m-b"}]))
    result = probe.models({"base_url": "https://api.example.test", "key": VALUE})
    assert result["listing"] is True and result["models"] == ["m-a", "m-b"]


def test_a_refused_key_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(probe, "_get", fake_get([], status=401))
    result = probe.models({"base_url": "https://api.example.test", "key": VALUE})
    assert result["ok"] is False
    assert result["status"] == 401
    assert result["case"] == "key_refused"


# -- the connection test --------------------------------------------------


def test_the_connection_test_names_its_case(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(status: int | None, error: str | None):
        def post(url, headers, body, timeout):  # noqa: ANN001, ANN202
            return status, error

        return post

    # A case code, and the raw text only in details
    cases = {
        401: "key_refused",
        404: "unknown_model",
        500: "failed",
        None: "unreachable",
    }
    for status, case in cases.items():
        monkeypatch.setattr(
            probe, "_post", answer(status, "unknown model: x" if status == 404 else "boom")
        )
        result = probe.test(
            {"base_url": "https://api.example.test/anthropic", "model": "m", "key": VALUE}
        )
        assert result["ok"] is False and result["case"] == case
        assert "boom" in (result.get("details") or "") or case == "unknown_model"


def test_a_connection_test_without_a_model_needs_no_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        raise AssertionError("no request without a model")

    monkeypatch.setattr(probe, "_post", forbidden)
    result = probe.test({"base_url": "https://api.example.test/anthropic"})
    assert result["case"] == "no_model"


# -- commands the user wrote ---------------------------------------------


def test_the_users_command_is_read_by_the_child() -> None:
    assert probe.resolve_key({"secret": {"command": "printf %s " + VALUE}}) == VALUE
    assert probe.resolve_key({"secret": {"command": f"echo {VALUE}"}}) == VALUE


def test_a_command_that_prints_nothing_is_a_missing_key() -> None:
    with pytest.raises(probe.KeyMissing) as empty:
        probe.resolve_key({"secret": {"command": "true"}})
    assert empty.value.code == "command_empty"
    with pytest.raises(probe.KeyMissing) as failed:
        probe.resolve_key({"secret": {"command": "exit 3"}})
    assert failed.value.code == "command_failed"


def test_on_windows_the_literal_variable_name_is_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """``cmd /c echo %NAME%`` prints ``%NAME%`` when the variable is missing (``echo`` does too)."""
    monkeypatch.setattr(probe, "WINDOWS", True)
    with pytest.raises(probe.KeyMissing) as missing:
        probe.resolve_key({"secret": {"command": "echo %NO_SUCH_KEY%"}})
    assert missing.value.code == "command_empty"
    monkeypatch.setattr(probe, "WINDOWS", False)
    assert probe.resolve_key({"secret": {"command": "echo %NO_SUCH_KEY%"}}) == "%NO_SUCH_KEY%"


def test_a_keyring_reference_is_read_here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    keyring_store.set("ds", VALUE)
    assert probe.resolve_key({"secret": {"keyring": "ds"}}) == VALUE
    with pytest.raises(probe.KeyMissing) as missing:
        probe.resolve_key({"secret": {"keyring": "missing"}})
    assert missing.value.code == "no_key"


def test_status_says_whether_the_key_resolves() -> None:
    assert probe.status({"secret": {"command": "printf %s " + VALUE}}) == {
        "ok": True,
        "case": None,
        "details": None,
    }
    failed = probe.status({"secret": {"command": "false"}})
    assert failed["ok"] is False and failed["case"] == "command_failed"


def test_a_command_connection_uses_its_own_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    folder = tmp_path / "config" / "chassis"
    folder.mkdir(parents=True)
    table(tmp_path / "config" / "chassis", 'command = "printf %s ' + VALUE + '"')
    catalog = ConnectionCatalog()
    helper = catalog.api_key_helper(catalog.get("ds"))
    assert helper == f"printf %s {VALUE}"
    # the profile's own reference, as the server hands it over: the child runs the command
    assert probe.status({"connection": "ds", "secret": {"command": helper}})["ok"] is True


# -- the balance ----------------------------------------------------------


def test_the_balance_comes_from_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"balance_infos": [{"currency": "USD", "total_balance": "1.09"}]}
    monkeypatch.setattr(probe, "_get", fake_get([], payload=payload))
    assert probe.balance({"key": VALUE}) == {"ok": True, "balance_usd": 1.09}


def test_a_failing_balance_is_a_plain_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(probe, "_get", fake_get([], status=500))
    result = probe.balance({"key": VALUE})
    assert result["ok"] is False and result["details"]


# -- a redirect is never followed ------------------------------


def _serve(status: int, location: str = "", body: bytes = b"{}"):
    """One local server that records every request, with a fixed answer."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            seen.append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
            length = int(self.headers.get("content-length") or 0)
            if length:
                self.rfile.read(length)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            seen.append({"method": "POST", "path": self.path, "headers": dict(self.headers)})
            length = int(self.headers.get("content-length") or 0)
            if length:
                self.rfile.read(length)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:  # noqa: ANN002
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}", seen


@pytest.fixture()
def local_server():
    servers: list[ThreadingHTTPServer] = []

    def start(status: int = 200, location: str = "", body: bytes = b"{}"):
        server, base, seen = _serve(status, location, body)
        servers.append(server)
        return base, seen

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_messages_models_and_test_do_not_follow_a_redirect(local_server) -> None:
    target, target_seen = local_server(status=200)
    redirecting, _ = local_server(status=302, location=f"{target}/v1/models")

    listing = probe.models({"base_url": redirecting, "key": VALUE})
    testing = probe.test({"base_url": redirecting, "model": "m", "key": VALUE})
    balance = probe.balance({"key": VALUE, "url": f"{redirecting}/user/balance"})

    for result, case in ((listing, "redirected"), (testing, "redirected"), (balance, "failed")):
        assert result["ok"] is False
        assert result["case"] == case
        assert result["details"] == f"the server redirects to {target}/v1/models"
    assert listing["status"] == 302 and testing["status"] == 302
    # the key never left the address the person configured
    assert target_seen == []


def test_a_redirect_on_the_first_url_skips_the_origin_fallback(local_server) -> None:
    redirecting, seen = local_server(status=302, location="http://127.0.0.1:1/v1/models")

    result = probe.models({"base_url": f"{redirecting}/anthropic", "key": VALUE})

    assert result["case"] == "redirected"
    assert [entry["path"] for entry in seen] == ["/anthropic/v1/models"]


def test_a_200_answer_still_works_over_the_opener(local_server) -> None:
    listing, seen = local_server(status=200, body=b'{"data": [{"id": "m-a"}]}')

    result = probe.models({"base_url": listing, "key": VALUE})

    assert result == {"ok": True, "listing": True, "models": ["m-a"], "status": 200}
    assert [entry["path"] for entry in seen] == ["/v1/models"]
