"""Connection wizard: the step-1 list, the checks, add, edit, remove, keys and the toml write.

S-00042, 8: an ACP agent or a connection with an API key (base URL + a key in the keyring or in a
variable); the key never reaches a file, an API response or a log.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import chassis.engines.harnesses as harnesses_module
from chassis.connections import login as login_module
from chassis.connections import repository as store
from chassis.connections import wizard as wizard_module
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.connection import shell_command_for_variable
from chassis.connections.facts import FactsCache
from chassis.connections.login import SIGNED_OUT, UNKNOWN, Login, login_of, login_row
from chassis.connections.router import router as connections_router
from chassis.connections.service import ConnectionService
from chassis.connections.wizard import harness_rows
from chassis.engines.harnesses import Harness
from facts_helpers import facts_answer

TOKEN = "connection-test-token"

ORIGINAL = """# my connections
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true

[other]
keep = "me"
"""


@pytest.fixture()
def connections_file(tmp_path: Path) -> Path:
    path = tmp_path / "connections.toml"
    path.write_text(ORIGINAL, encoding="utf-8", newline="\n")
    return path


@pytest.fixture()
def catalog(connections_file: Path, tmp_path: Path) -> ConnectionCatalog:
    return ConnectionCatalog(connections_file)


@pytest.fixture()
def probed() -> list[dict]:
    return []


def make_client(catalog: ConnectionCatalog, tmp_path: Path, probe=None, child=None) -> TestClient:
    """*probe* answers the probe child's "harness" question (the facts of an agent)."""
    app = FastAPI()
    extra = {}
    if probe is not None:
        catalog._facts = FactsCache(runner=probe)  # noqa: SLF001
    if child is not None:
        extra["child"] = child
    app.state.connection_service = ConnectionService(catalog, **extra)
    app.include_router(connections_router)
    return TestClient(app, base_url="http://127.0.0.1:8800")


def probe_with(calls: list[dict]):
    def fake_probe(request):
        calls.append(request)
        return facts_answer(
            [("opencode-go/deepseek-v4.1-flash", "DeepSeek")],
            efforts={"opencode-go/deepseek-v4.1-flash": ["low", "high", "max", "default"]},
        )

    return fake_probe


def test_harnesses_lists_the_table_with_what_is_missing(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Step 1 of the wizard: every harness, why one cannot start, and its connections."""
    monkeypatch.setattr(
        harnesses_module.shutil,
        "which",
        lambda name, path=None: None if name in ("npm", "opencode") else "/bin/" + name,
    )
    client = make_client(catalog, tmp_path)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}

    assert {"claude-code", "opencode", "codex", "gemini", "custom-acp"} <= set(rows)
    claude = rows["claude-code"]
    assert claude["installed"] is False and claude["missing"] == ["npm"]
    assert claude["supports_endpoint"] is True and claude["verified"] is True
    assert claude["login_hint"] == "claude auth login"
    assert claude["configured"] == ["claude-pro", "deepseek"]
    opencode = rows["opencode"]
    assert opencode["missing"] == ["opencode"] and opencode["supports_endpoint"] is False
    assert opencode["configured"] == [] and opencode["via"] == "binary"
    assert rows["codex"]["verified"] is True and rows["codex"]["missing"] == ["npm"]
    assert rows["custom-acp"]["installed"] is True


def test_harnesses_say_whether_the_agent_itself_is_signed_in(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Step 2 of the onboarding: an agent signed in on its own is connected without a login hint."""
    monkeypatch.setattr(harnesses_module.shutil, "which", lambda name, path=None: "/bin/" + name)
    monkeypatch.setattr(login_module, "claude_executable", lambda: "claude")
    monkeypatch.setattr(login_module, "LOGIN_API_RETRY_S", 0)
    answers = {
        "opencode": ("No authenticated integrations\n", 0),
        "codex": ("Logged in using ChatGPT\n", 0),
        "claude": ('{"loggedIn": true, "loginExpiresAt": "2999-01-01T00:00:00.000Z"}', 0),
        "agy": ("Error: Please sign in to view account usage.\n", 1),
    }

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        text, code = answers[argv[0]]
        return subprocess.CompletedProcess(argv, code, stdout=text, stderr="")

    monkeypatch.setattr(login_module.subprocess, "run", run)
    client = make_client(catalog, tmp_path)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert rows["opencode"]["login_state"] == "signed_out"  # exits 0, but nobody is signed in
    assert rows["codex"]["login_state"] == "ok" and rows["codex"]["login_expires"] is None
    assert rows["claude-code"]["login_state"] == "ok"  # asked although it has a connection
    assert rows["claude-code"]["login_expires"].startswith("2999-01-01")
    assert rows["gemini"]["login_state"] == "unknown"  # no way to ask
    assert rows["antigravity"]["login_state"] == "signed_out"

    answers["opencode"] = ("OpenCode Console  stored\n", 0)
    answers["codex"] = ("Not logged in\n", 1)
    answers["claude"] = ('{"loggedIn": true, "loginExpiresAt": "2020-01-01T00:00:00Z"}', 0)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert rows["opencode"]["login_state"] == "ok" and rows["codex"]["login_state"] == "signed_out"
    assert rows["claude-code"]["login_state"] == "expired"
    answers["claude"] = ('{"loggedIn": false}', 1)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert rows["claude-code"]["login_state"] == "signed_out"  # the JSON decides despite exit 1
    answers["claude"] = ('{"loggedIn": false}', 0)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert rows["claude-code"]["login_state"] == "signed_out"
    assert "email" not in rows["claude-code"]

    def broken(argv, **_kwargs):  # noqa: ANN001, ANN202
        raise subprocess.TimeoutExpired(argv, 10)

    monkeypatch.setattr(login_module.subprocess, "run", broken)
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert rows["opencode"]["login_state"] == "unknown"


def test_the_login_commands_run_in_the_neutral_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    from chassis.core import userdirs

    seen: list[object] = []

    def run(argv, **kwargs):  # noqa: ANN001, ANN202
        seen.append(kwargs.get("cwd"))
        return subprocess.CompletedProcess(argv, 0, stdout="ok\n", stderr="")

    monkeypatch.setattr(login_module.subprocess, "run", run)

    login_module._run(("codex", "login", "status"))

    assert seen == [userdirs.neutral_dir()]


def test_claude_status_saying_signed_out_decides_even_with_exit_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`claude auth status` prints `loggedIn: false` and exits 1 when signed out."""
    harness = Harness(id="claude-code", label="Claude Code", command="claude")
    monkeypatch.setattr(login_module, "claude_executable", lambda: "claude")
    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 1, stdout='{"loggedIn": false}'),
    )
    assert login_of(harness).state == SIGNED_OUT


def test_claude_status_that_exits_1_without_json_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A status command that fails with no answer in its stdout says nothing."""
    harness = Harness(id="claude-code", label="Claude Code", command="claude")
    monkeypatch.setattr(login_module, "claude_executable", lambda: "claude")
    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 1, stdout="Error: not logged in\n"),
    )
    assert login_of(harness).state == UNKNOWN


def test_the_kind_of_a_login_is_read_but_never_the_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The plan or the API key, never the email or the organisation."""
    harness = Harness(id="claude-code", label="Claude Code", command="claude")
    monkeypatch.setattr(login_module, "claude_executable", lambda: "claude")
    pod_status = (
        '{"loggedIn": true, "authMethod": "claude.ai", "subscriptionType": "pro",'
        ' "email": "me@example.com", "orgName": "My Org"}'
    )
    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 0, stdout=pod_status),
    )
    plan = login_of(harness)
    assert plan.state == login_module.OK
    assert (plan.kind, plan.detail) == (login_module.ACCOUNT, "claude.ai · Pro")
    assert "example.com" not in (plan.detail or "") and "My Org" not in (plan.detail or "")

    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(
            argv, 0, stdout='{"loggedIn": true, "authMethod": "api-key"}'
        ),
    )
    key = login_of(harness)
    assert (key.state, key.kind, key.detail) == (login_module.OK, login_module.API_KEY, None)


def test_codex_login_status_names_chatgpt_or_an_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = Harness(id="codex", label="Codex", command="codex")
    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 0, stdout="Logged in using ChatGPT\n"),
    )
    account = login_of(harness)
    assert (account.state, account.kind, account.detail) == (
        login_module.OK,
        login_module.ACCOUNT,
        "ChatGPT",
    )
    monkeypatch.setattr(
        login_module,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 0, stdout="Logged in using an API key\n"),
    )
    assert login_of(harness).kind == login_module.API_KEY


def test_antigravity_usage_says_whether_agy_is_signed_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = Harness(id="antigravity", label="Antigravity", command="agy")
    seen: list[tuple[str, ...]] = []
    four_lines = (
        "Gemini Models\tWeekly Limit Remaining\t93%\t2026-12-13T19:09:11Z\n"
        "Gemini Models\tFive Hour Limit Remaining\t98%\t2026-12-11T12:50:41Z\n"
        "Claude and GPT models\tWeekly Limit Remaining\t100%\t\n"
        "Claude and GPT models\tFive Hour Limit Remaining\t100%\t\n"
    )

    def run(argv: tuple[str, ...], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append(argv)
        if len(seen) == 1:
            return subprocess.CompletedProcess(
                argv, 1, stdout="Error: Please sign in to view account usage.\n", stderr=""
            )
        return subprocess.CompletedProcess(argv, 0, stdout=four_lines, stderr="")

    monkeypatch.setattr(login_module, "_run", run)

    assert login_of(harness).state == SIGNED_OUT
    assert login_of(harness).state == login_module.OK
    assert seen == [("agy", "usage"), ("agy", "usage")]


def test_an_opencode_console_login_gone_is_signed_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stored credentials are not enough when ``OpencodeConsole.SignedOut``."""
    harness = Harness(id="opencode", label="OpenCode", command="opencode")

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        if "auth" in argv:
            return subprocess.CompletedProcess(
                argv, 0, stdout="OpenCode Console stored\n", stderr=""
            )
        assert argv == ("opencode", "api", "GET", "/api/provider")
        return subprocess.CompletedProcess(
            argv, 1, stdout="", stderr="error: OpencodeConsole.SignedOut\n"
        )

    monkeypatch.setattr(login_module.subprocess, "run", run)
    login = login_of(harness)
    assert (login.state, login.kind) == (login_module.SIGNED_OUT, login_module.CONSOLE)


def test_an_opencode_console_names_its_providers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = Harness(id="opencode", label="OpenCode", command="opencode")
    providers = (
        '{"data": [{"id": "opencode", "name": "ada / OpenCode"},'
        ' {"id": "opencode-go", "name": "OpenCode Go"}]}'
    )

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        if "api" in argv:
            assert argv == ("opencode", "api", "GET", "/api/provider")
        text = "OpenCode Console stored\n" if "auth" in argv else providers
        return subprocess.CompletedProcess(argv, 0, stdout=text, stderr="")

    monkeypatch.setattr(login_module.subprocess, "run", run)
    login = login_of(harness)
    assert (login.state, login.kind) == (login_module.OK, login_module.PROVIDERS)
    assert login.detail == "ada / OpenCode · OpenCode Go"


def test_doctor_lines_say_each_login_and_how_to_fix_it() -> None:
    harness = Harness(
        id="claude-code", label="Claude Code", command="x", login_hint="claude auth login"
    )
    expired = login_row(harness, Login("expired", "2026-11-23T10:00:00Z"))
    assert expired[0] == "warn" and "2026-11-23" in expired[2] and "claude auth login" in expired[2]
    assert login_row(harness, Login("ok", "2026-12-23T10:00:00Z"))[2].endswith(
        "valid until 2026-12-23"
    )
    assert login_row(harness, Login("ok"))[2].endswith("credentials found")
    assert login_row(harness, Login())[0] == "warn"


def test_checking_a_harness_that_has_no_connection_yet_lists_its_models(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The wizard checks a harness before any connection of it exists (Claude Code's own list)."""
    monkeypatch.setattr(harnesses_module.shutil, "which", lambda name, path=None: "/bin/" + name)
    client = make_client(catalog, tmp_path)
    answer = client.post("/api/connections/check", json={"id": "claude-code"}).json()

    assert answer["ok"] is True and answer["harness"] == "claude-code"
    assert "claude-opus-5-5" in answer["models"]
    assert answer["model_labels"]["claude-opus-5-5"] == "Opus 5.5"


def test_only_configured_connections_are_listed(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    client = make_client(catalog, tmp_path)
    ids = [row["id"] for row in client.get("/api/connections").json()]
    assert ids == ["claude-pro", "deepseek"]  # opencode is not configured yet


def test_a_listing_that_fails_for_the_login_hides_the_saved_models(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The login error replaces the saved list, and the check says what to run."""
    monkeypatch.setattr(harnesses_module.shutil, "which", lambda name, path=None: "/bin/" + name)

    def login_gone(request: dict) -> dict:
        assert request["harness"] == "claude-code"
        return {
            "ok": False,
            "case": "failed",
            "details": "OAuth session expired and could not be refreshed",
        }

    client = make_client(catalog, tmp_path, probe=login_gone)
    # The list is read from the last check: ask the agent once, as the server does.
    catalog.refresh_models()
    info = next(row for row in client.get("/api/connections").json() if row["id"] == "claude-pro")

    assert info["login_state"] == "expired"
    assert info["login_hint"] == "claude auth login"
    assert info["models"] == [] and info["available_models"] == []
    check = client.post("/api/connections/check", json={"id": "claude-code"}).json()
    assert check["ok"] is False
    assert "login expired" in check["error"] and "claude auth login" in check["error"]


def test_a_login_that_came_back_asks_for_the_models_again(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Agents step's "check again" sees the new login and probes the list once more."""
    login_gone = {
        "ok": False,
        "case": "failed",
        "details": "OAuth session expired and could not be refreshed",
    }

    catalog._facts = FactsCache(runner=lambda request: login_gone)  # noqa: SLF001
    # Reading a list never asks the agent: the check does, as the server's start does.
    catalog.refresh_models()
    assert next(row for row in catalog.list() if row.id == "claude-pro").login_state == "expired"

    answer = facts_answer([("claude-opus-5-5", "Opus 5.5"), ("claude-opus-4-8", "Opus 4.8")])
    catalog._facts = FactsCache(runner=lambda request: answer)  # noqa: SLF001
    # Only the check itself may probe: the periodic refresh is off, as it is not due yet.
    monkeypatch.setattr(ConnectionCatalog, "refresh_models_in_background", lambda self: None)
    monkeypatch.setattr(wizard_module, "login_of", lambda harness: Login("ok"))

    rows = harness_rows(catalog)

    assert catalog.login_state("claude-pro") is None
    info = next(row for row in catalog.list() if row.id == "claude-pro")
    assert info.login_state == "" and "claude-opus-4-8" in info.models
    assert next(row for row in rows if row.id == "claude-code").login_state == "ok"


def test_a_login_that_came_back_asks_again_even_when_no_listing_failed(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude lists its models while signed out, so its probe never failed: the status
    command going signed_out -> ok must still ask for the list, and ok -> ok must not."""
    calls: list[dict] = []

    def answer(request: dict) -> dict:
        calls.append(request)
        return facts_answer([("claude-opus-5-5", "Opus 5.5")])

    catalog._facts = FactsCache(runner=answer)  # noqa: SLF001
    catalog.discover(catalog.get("claude-pro"))  # a listing that worked: no login failure recorded
    # Only the check itself may probe: the periodic refresh is off, as it is not due yet.
    monkeypatch.setattr(ConnectionCatalog, "refresh_models_in_background", lambda self: None)
    login = {"state": "signed_out"}
    monkeypatch.setattr(wizard_module, "login_of", lambda harness: Login(login["state"]))

    harness_rows(catalog)
    assert len(calls) == 1  # the first answer is a baseline: nothing to ask again

    login["state"] = "ok"
    harness_rows(catalog)
    asked = [request["connection"] for request in calls[1:]]
    assert asked == ["claude-pro", "deepseek"]  # every configured connection of the agent

    harness_rows(catalog)
    assert len(calls) == 3  # ok again: no second probe


def test_another_listing_failure_keeps_the_saved_models(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harnesses_module.shutil, "which", lambda name, path=None: "/bin/" + name)

    def broken(request: dict) -> dict:
        return {"ok": False, "case": "failed", "details": "the agent crashed"}

    catalog.discover(catalog.get("claude-pro"))  # one good listing, then the failure
    client = make_client(catalog, tmp_path, probe=broken)
    info = next(row for row in client.get("/api/connections").json() if row["id"] == "claude-pro")

    assert info["login_state"] == ""
    assert "claude-opus-5-5" in info["models"]


def test_check_says_one_sentence_and_keeps_the_details_separate(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recap "OpenCode does not answer", with the technical text behind Dettagli."""
    client = make_client(catalog, tmp_path)
    monkeypatch.setattr(
        harnesses_module.shutil,
        "which",
        lambda name: None if name == "opencode" else shutil.which(name),
    )
    missing = client.post("/api/connections/check", json={"id": "opencode"}).json()
    assert missing["ok"] is False
    assert missing["error"] == "OpenCode is not installed"  # one sentence, for the user
    assert "not found on PATH" in missing["details"]
    assert missing["installed"] is False

    assert client.post("/api/connections/check", json={"id": "nope"}).status_code == 404


def test_check_never_returns_a_key(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    key_file = tmp_path / "keys"
    key_file.write_text("export GATEWAY_KEY=sk-secret-123\n", encoding="utf-8", newline="\n")
    catalog = ConnectionCatalog(tmp_path / "connections.toml")
    client = make_client(catalog, tmp_path)
    body = client.get("/api/connections").json()
    assert "sk-secret-123" not in str(body)
    assert all("secret" not in str(item.get("env", {})) for item in body)


def test_add_probes_efforts_and_keeps_the_rest_of_the_file(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path, probed: list[dict]
) -> None:
    client = make_client(catalog, tmp_path, probe_with(probed))
    response = client.post(
        "/api/connections",
        json={
            "id": "opencode",
            "models": ["opencode-go/deepseek-v4.1-flash", "opencode-go/kimi-k3"],
        },
    )
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["id"] == "opencode"
    assert info["efforts"]["opencode-go/deepseek-v4.1-flash"] == ["low", "high", "max"]
    assert probed and probed[0]["wanted"] == [
        "opencode-go/deepseek-v4.1-flash",
        "opencode-go/kimi-k3",
    ]

    text = connections_file.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    assert data["connections"]["opencode"]["enabled"] is True
    assert data["connections"]["opencode"]["harness"] == "opencode"
    # a model the probe gave no levels is stored as known with none
    assert data["connections"]["opencode"]["efforts"] == {
        "opencode-go/deepseek-v4.1-flash": ["low", "high", "max", "default"],
        "opencode-go/kimi-k3": [],
    }
    # every other table, and the comment, is still there
    assert "# my connections" in text
    assert data["connections"]["deepseek"]["label"] == "DeepSeek"
    assert data["other"] == {"keep": "me"}
    assert text.count("[connections.opencode]") == 1


def test_saving_twice_replaces_one_table(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path, probed: list[dict]
) -> None:
    client = make_client(catalog, tmp_path, probe_with(probed))
    first = {"id": "opencode", "models": ["a/b"]}
    second = {"id": "opencode", "models": ["a/b", "c/d"]}
    assert client.post("/api/connections", json=first).status_code == 200
    assert client.post("/api/connections", json=second).status_code == 200
    text = connections_file.read_text(encoding="utf-8")
    assert text.count("[connections.opencode]") == 1
    table = tomllib.loads(text)["connections"]["opencode"]
    assert table["models"] == ["a/b", "c/d"]
    # No default model is written any more
    assert "default_model" not in table


def test_default_model_and_effort_are_saved_listed_and_cleared(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path, probed: list[dict]
) -> None:
    client = make_client(catalog, tmp_path, probe_with(probed))
    body = {"id": "opencode", "models": ["a/b", "c/d"]}
    assert client.post("/api/connections", json=body).status_code == 200
    chosen = {**body, "default_model": "c/d", "default_effort": "high"}
    response = client.post("/api/connections", json=chosen)
    assert response.status_code == 200, response.text
    assert response.json()["default_model"] == "c/d"
    assert response.json()["default_effort"] == "high"
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["opencode"]
    assert table["default_model"] == "c/d"
    assert table["default_effort"] == "high"

    # a later save that does not mention them keeps them; an empty value clears them
    assert client.post("/api/connections", json=body).json()["default_model"] == "c/d"
    empty = {"default_model": "", "default_effort": ""}
    cleared = client.post("/api/connections", json={**body, **empty})
    assert cleared.json()["default_model"] is None
    assert cleared.json()["default_effort"] is None


def test_saved_models_are_sorted_and_the_default_must_be_one_of_them(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path, probed: list[dict]
) -> None:
    client = make_client(catalog, tmp_path, probe_with(probed))
    first = {"id": "opencode", "models": ["z/last", "a/first", "m/mid"], "default_model": "m/mid"}
    assert client.post("/api/connections", json=first).status_code == 200
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["opencode"]
    assert table["models"] == ["a/first", "m/mid", "z/last"]
    assert table["default_model"] == "m/mid"

    # unchecking the default clears it, and its effort with it
    saved = client.post(
        "/api/connections",
        json={"id": "opencode", "models": ["z/last", "a/first"], "default_effort": "high"},
    ).json()
    assert saved["models"] == ["a/first", "z/last"]
    assert saved["default_model"] is None
    assert saved["default_effort"] is None

    # an id the connection no longer reports stays until the user removes it
    kept = client.post("/api/connections", json={"id": "opencode", "models": ["old", "a/first"]})
    assert kept.json()["models"] == ["a/first", "old"]


def test_a_failing_probe_still_saves_the_connection(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    client = make_client(catalog, tmp_path, lambda request: {"ok": False})
    response = client.post("/api/connections", json={"id": "opencode", "models": ["a/b"]})
    assert response.status_code == 200, response.text
    assert response.json()["efforts"] == {}
    assert tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["opencode"][
        "enabled"
    ]


def test_remove_flips_enabled_and_keeps_the_models(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path, probed: list[dict]
) -> None:
    client = make_client(catalog, tmp_path, probe_with(probed))
    client.post("/api/connections", json={"id": "opencode", "models": ["a/b"]})
    response = client.delete("/api/connections/opencode")
    assert response.status_code == 200
    data = tomllib.loads(connections_file.read_text(encoding="utf-8"))
    assert data["connections"]["opencode"]["enabled"] is False
    assert data["connections"]["opencode"]["models"] == ["a/b"]  # the table survives
    assert "opencode" not in [row["id"] for row in client.get("/api/connections").json()]

    # The subscription can be removed too, and the wizard offers it again
    assert client.delete("/api/connections/claude-pro").status_code == 200
    assert client.delete("/api/connections/nope").status_code == 404


def test_the_catalog_sees_a_new_table_without_a_restart(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    client = make_client(catalog, tmp_path)
    assert "opencode" not in [row["id"] for row in client.get("/api/connections").json()]

    with connections_file.open("a", encoding="utf-8") as handle:
        handle.write('\n[connections.opencode]\nharness = "opencode"\nenabled = true\n')
    # the stamp is (mtime_ns, size): the write changed both
    ids = [row["id"] for row in client.get("/api/connections").json()]
    assert ids == ["claude-pro", "opencode", "deepseek"]


def test_the_toml_writer_refuses_an_unknown_id(connections_file: Path) -> None:
    with pytest.raises(store.ConnectionFileError):
        store.write_connection(connections_file, "bad id", {"enabled": True})


def test_the_which_lookup_is_shared(monkeypatch: pytest.MonkeyPatch) -> None:
    """The check and the catalog agree on what "installed" means."""
    assert shutil.which is not None
    monkeypatch.setenv("PATH", "")
    assert shutil.which("opencode") is None


def test_the_keyring_status_is_reported(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    client = make_client(catalog, tmp_path)
    body = client.get("/api/connections/keyring").json()
    # the memory backend in tests is available; nothing about the real keyring is touched
    assert body == {"available": True, "kind": None, "reason": None}


def test_a_missing_keyring_module_is_named_as_such(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale install (no ``keyring``) is not "no keyring on this system"."""
    from chassis.connections import keyring_store

    def missing() -> None:
        raise ImportError("No module named 'keyring'")

    monkeypatch.setattr(keyring_store, "_backend", missing)
    client = make_client(catalog, tmp_path)
    body = client.get("/api/connections/keyring").json()
    assert body["available"] is False
    assert body["kind"] == "module_missing"
    assert "keyring" in body["reason"].lower()

    # and the save says the same, instead of blaming the machine
    response = client.post(
        "/api/connections",
        json={
            "id": "ds",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["m"],
            "secret": {"keyring": "ds"},
            "key": "sk-value",
        },
    )
    assert response.status_code == 400
    assert "module_missing" in response.json()["detail"]


def test_the_presets_carry_their_addresses_and_the_variable_name(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One table of known connections; the models are never in it."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-never-in-the-answer")
    client = make_client(catalog, tmp_path)
    body = client.get("/api/connections/presets").json()
    assert [preset["id"] for preset in body] == ["deepseek", "glm", "kimi", "mimo"]
    deepseek = body[0]
    assert deepseek["label"] == "DeepSeek"
    assert deepseek["env"] == "DEEPSEEK_API_KEY" and deepseek["env_found"] is True
    assert deepseek["endpoints"] == [
        {
            "id": "anthropic",
            "label": "Anthropic API",
            "url": "https://api.deepseek.com/anthropic",
        }
    ]
    assert deepseek["docs"].startswith("https://")
    mimo = next(preset for preset in body if preset["id"] == "mimo")
    assert [endpoint["id"] for endpoint in mimo["endpoints"]] == [
        "token-plan-cn",
        "token-plan-sgp",
        "token-plan-ams",
        "payg",
    ]
    # only whether the variable exists, never its value; and no models in the table
    assert "sk-never-in-the-answer" not in str(body)
    assert all("models" not in preset for preset in body)


def test_no_pasted_key_falls_back_to_the_preset_variable(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """Chassis writes the ``printenv`` command itself; the user types nothing."""
    client = make_client(catalog, tmp_path)
    response = client.post(
        "/api/connections",
        json={
            "id": "ds-fallback",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["deepseek-v4.1-flash"],
            "secret": {"keyring": "deepseek", "env_name": "DEEPSEEK_API_KEY"},
        },
    )
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["secret_source"] == "command"
    assert info["secret_command"] == shell_command_for_variable("DEEPSEEK_API_KEY")
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"][
        "ds-fallback"
    ]
    assert table["secret"] == {"command": shell_command_for_variable("DEEPSEEK_API_KEY")}


def test_models_and_test_run_in_the_probe_child(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    """The handler passes the reference (and a pasted key) on, nothing else."""
    calls: list[tuple[str, dict]] = []

    def child(action: str, payload: dict) -> dict:
        calls.append((action, payload))
        if action == "models":
            return {"ok": True, "listing": True, "models": ["m-a", "m-b"], "status": 200}
        return {"ok": True, "status": 200, "case": "ok"}

    client = make_client(catalog, tmp_path, child=child)
    models = client.post(
        "/api/connections/models",
        json={
            "base_url": "https://api.deepseek.com/anthropic",
            "secret": {"keyring": "ds"},
            "connection": "ds",
        },
    ).json()
    assert models["listing"] is True and models["models"] == ["m-a", "m-b"]
    assert calls[-1] == (
        "models",
        {
            "base_url": "https://api.deepseek.com/anthropic",
            "secret": {"keyring": "ds"},
            "key": None,
            "connection": "ds",
        },
    )

    tested = client.post(
        "/api/connections/test-connection",
        json={
            "base_url": "https://api.deepseek.com/anthropic",
            "model": "m-a",
            "key": "sk-pasted-once",
        },
    ).json()
    assert tested["case"] == "ok"
    action, payload = calls[-1]
    assert action == "test" and payload["key"] == "sk-pasted-once"
    assert payload["model"] == "m-a"


def test_the_server_never_resolves_a_key_for_a_probe(
    catalog: ConnectionCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keyring is read by the child only: the handler must not touch it."""

    from chassis.connections import keyring_store

    def forbidden(connection_id: str):  # noqa: ANN202
        raise AssertionError("the server must not read the keyring for a probe")

    monkeypatch.setattr(keyring_store, "get", forbidden)
    seen: list[str] = []
    client = make_client(
        catalog, tmp_path, child=lambda action, payload: seen.append(action) or {"ok": False}
    )
    client.post(
        "/api/connections/models",
        json={"base_url": "https://api.example.test/anthropic", "secret": {"keyring": "ds"}},
    )
    client.post(
        "/api/connections/test-connection",
        json={
            "base_url": "https://api.example.test/anthropic",
            "model": "m",
            "secret": {"keyring": "ds"},
        },
    )
    assert seen == ["models", "test"]


def test_the_probe_child_speaks_for_the_connection_test(
    catalog: ConnectionCatalog, tmp_path: Path
) -> None:
    """The sentences come from the child; the handler maps them, it does not invent."""
    cases = ("key_refused", "unknown_model", "wrong_address", "unreachable", "failed")
    for case in cases:
        client = make_client(
            catalog,
            tmp_path,
            child=lambda action, payload, case=case: {
                "ok": False,
                "case": case,
                "status": 500 if case == "failed" else None,
                "details": "boom",
            },
        )
        body = client.post(
            "/api/connections/test-connection",
            json={
                "base_url": "https://api.example.test/anthropic",
                "model": "m",
                "key": "sk-never-in-an-answer",
            },
        ).json()
        # a code for the UI; the raw text stays in details, for "Dettagli"
        assert body["ok"] is False and body["case"] == case
        assert body["details"] == "boom"
        assert "sk-never-in-an-answer" not in str(body)


def test_a_connection_test_without_a_model_is_refused(
    catalog: ConnectionCatalog, tmp_path: Path
) -> None:
    """The button waits for a checked model; the child says so plainly."""
    client = make_client(
        catalog,
        tmp_path,
        child=lambda action, payload: {"ok": False, "case": "no_model"},
    )
    body = client.post(
        "/api/connections/test-connection",
        json={"base_url": "https://api.example.test/anthropic", "key": "k"},
    ).json()
    assert body["ok"] is False
    assert body["case"] == "no_model"


def test_saving_an_api_key_connection_stores_the_key_in_the_keyring(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """The file keeps a reference, the key goes to the keyring, never to the file."""
    from chassis.connections import keyring_store

    client = make_client(catalog, tmp_path)
    response = client.post(
        "/api/connections",
        json={
            "id": "ds-key",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["deepseek-v4.1-flash"],
            "secret": {"keyring": "ds-key"},
            "key": "sk-secret-123",
        },
    )
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["secret_source"] == "keyring"
    assert "sk-secret-123" not in str(info)

    text = connections_file.read_text(encoding="utf-8")
    assert "sk-secret-123" not in text
    table = tomllib.loads(text)["connections"]["ds-key"]
    assert table["endpoint"] == "https://api.deepseek.com/anthropic"
    assert "env" not in table
    assert table["secret"] == {"keyring": "ds-key"}
    assert table["models"] == ["deepseek-v4.1-flash"]
    assert "default_model" not in table
    assert keyring_store.get("ds-key") == "sk-secret-123"

    # the key helper prints exactly the value
    assert catalog.secret_value("ds-key") == "sk-secret-123"


def test_saving_a_command_connection_keeps_the_command_and_no_value(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """A command the user wrote is stored as text, never run by the server."""
    client = make_client(catalog, tmp_path)
    command = "bash -lc 'printf %s \"$GATEWAY_KEY\"'"
    response = client.post(
        "/api/connections",
        json={
            "id": "my-gateway",
            "new_connection": True,
            "label": "My gateway",
            "harness": "claude-code",
            "endpoint": "https://gateway.example.test/anthropic",
            "models": ["big-model"],
            "secret": {"command": command},
        },
    )
    assert response.status_code == 200, response.text
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["my-gateway"]
    assert table["secret"] == {"command": command}
    info = response.json()
    assert info["secret_source"] == "command"
    assert info["secret_command"] == command
    # the session hands the command to Claude Code as apiKeyHelper, untouched
    assert catalog.api_key_helper(catalog.get("my-gateway")) == command


def test_a_command_cannot_carry_a_new_line(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    client = make_client(catalog, tmp_path)
    response = client.post(
        "/api/connections",
        json={
            "id": "multi",
            "new_connection": True,
            "label": "Multi",
            "harness": "claude-code",
            "endpoint": "https://m.example.test/anthropic",
            "models": ["m"],
            "secret": {"command": "printf a\nprintf b"},
        },
    )
    assert response.status_code == 400
    assert "one line" in response.json()["detail"]


def test_the_key_status_comes_from_the_probe(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    """The edit modal shows whether the key resolves now, never a value."""
    client = make_client(
        catalog,
        tmp_path,
        child=lambda action, payload: {
            "ok": False,
            "case": "command_empty",
            "details": "the command printed no key",
        },
    )
    client.post(
        "/api/connections",
        json={
            "id": "cmd",
            "new_connection": True,
            "label": "Cmd",
            "harness": "claude-code",
            "endpoint": "https://c.example.test/anthropic",
            "models": ["m"],
            "secret": {"command": "false"},
        },
    )
    body = client.get("/api/connections/cmd/secret-status").json()
    assert body == {
        "ok": False,
        "case": "command_empty",
        "details": "the command printed no key",
    }


def test_a_pasted_key_is_required_for_the_keyring_path(
    catalog: ConnectionCatalog, tmp_path: Path
) -> None:
    client = make_client(catalog, tmp_path)
    response = client.post(
        "/api/connections",
        json={
            "id": "ds-key",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["deepseek-v4.1-flash"],
            "secret": {"keyring": "ds-key"},
        },
    )
    assert response.status_code == 400
    assert "paste the key" in response.json()["detail"]


def test_a_new_key_can_replace_the_old_one(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    from chassis.connections import keyring_store

    client = make_client(catalog, tmp_path)
    client.post(
        "/api/connections",
        json={
            "id": "ds-key",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["deepseek-v4.1-flash"],
            "secret": {"keyring": "ds-key"},
            "key": "first-key",
        },
    )
    response = client.post(
        "/api/connections/ds-key/secret",
        json={"secret": {"keyring": "ds-key"}, "key": "second-key"},
    )
    assert response.status_code == 200, response.text
    assert keyring_store.get("ds-key") == "second-key"
    # switching to a command drops the keyring entry and stores the text
    switched = client.post(
        "/api/connections/ds-key/secret", json={"secret": {"command": "pass show deepseek"}}
    )
    assert switched.status_code == 200
    assert switched.json()["secret_source"] == "command"
    assert keyring_store.get("ds-key") is None
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["ds-key"]
    assert table["secret"] == {"command": "pass show deepseek"}


def test_another_endpoint_of_the_same_connection_can_be_chosen(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """MiMo has four clusters; the edit modal moves the base URL, nothing else."""
    client = make_client(catalog, tmp_path)
    body = {
        "id": "mimo",
        "new_connection": True,
        "label": "MiMo",
        "harness": "claude-code",
        "endpoint": "https://token-plan-cn.xiaomimimo.com/anthropic",
        "models": ["m"],
        "secret": {"command": "printenv MIMO_API_KEY"},
    }
    assert client.post("/api/connections", json=body).status_code == 200
    moved = client.post(
        "/api/connections",
        json={
            "id": "mimo",
            "endpoint": "https://token-plan-sgp.xiaomimimo.com/anthropic",
        },
    )
    assert moved.status_code == 200, moved.text
    info = moved.json()
    assert info["endpoint"] == "https://token-plan-sgp.xiaomimimo.com/anthropic"
    assert info["secret_source"] == "command"
    assert info["models"] == ["m"]
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["mimo"]
    assert table["secret"] == {"command": "printenv MIMO_API_KEY"}


def test_removing_a_connection_deletes_its_keyring_entry(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    from chassis.connections import keyring_store

    client = make_client(catalog, tmp_path)
    client.post(
        "/api/connections",
        json={
            "id": "ds-key",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["deepseek-v4.1-flash"],
            "secret": {"keyring": "ds-key"},
            "key": "sk-secret-123",
        },
    )
    assert keyring_store.get("ds-key") == "sk-secret-123"
    body = client.delete("/api/connections/ds-key").json()
    assert body["keyring_deleted"] is True
    assert keyring_store.get("ds-key") is None
    # the table survives, disabled
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["ds-key"]
    assert table["enabled"] is False


def test_a_new_connection_cannot_reuse_an_id(catalog: ConnectionCatalog, tmp_path: Path) -> None:
    client = make_client(catalog, tmp_path)
    body = {
        "id": "deepseek",  # in the fixture's file already
        "new_connection": True,
        "base_url": "https://api.example.test/anthropic",
        "models": ["m"],
        "secret": {"keyring": "deepseek"},
        "key": "k",
    }
    response = client.post("/api/connections", json=body)
    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]


def test_the_slug_comes_from_the_label() -> None:
    from chassis.connections.service import slug_for, validate_base_url

    assert slug_for("My Gateway!") == "my-gateway"
    assert slug_for("") == "endpoint"
    assert validate_base_url("https://api.z.ai/api/anthropic") is None
    assert validate_base_url("http://localhost:8080/x") is None
    assert validate_base_url("http://example.test") is not None


def test_the_claude_subscription_can_be_removed_and_added_back(
    catalog: ConnectionCatalog, tmp_path: Path
) -> None:
    """Removing Claude Pro disables it; the wizard offers it again and saves it."""
    client = make_client(catalog, tmp_path)
    assert client.delete("/api/connections/claude-pro").status_code == 200
    ids = [row["id"] for row in client.get("/api/connections").json()]
    assert "claude-pro" not in ids
    rows = {row["id"]: row for row in client.get("/api/harnesses").json()}
    assert "claude-pro" not in rows["claude-code"]["configured"]
    again = client.post(
        "/api/connections",
        json={"id": "claude-pro", "harness": "claude-code", "models": ["opus"]},
    )
    assert again.status_code == 200, again.text
    assert again.json()["harness"] == "claude-code"
    assert "claude-pro" in [item["id"] for item in client.get("/api/connections").json()]


def test_a_save_probes_only_the_models_it_has_not_seen(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """The effort probe opens one ACP session per model, so a save must not pay twice.

    The first save probes the two checked models; the second one, with the same models, probes
    nothing at all, which is what makes saving an unchanged connection fast.
    """
    import time

    seen: list[list[str]] = []

    def slow_probe(request):
        if request["harness"] != "opencode":  # the background refresh asks the others too
            return {"ok": False}
        seen.append(list(request["wanted"]))
        time.sleep(0.1)  # one ACP session is not free
        return facts_answer(
            [(model, model) for model in request["wanted"]],
            efforts={model: ["low", "high"] for model in request["wanted"]},
        )

    client = make_client(catalog, tmp_path, slow_probe)
    body = {"id": "opencode", "models": ["a/one", "a/two"]}

    assert client.post("/api/connections", json=body).status_code == 200
    assert seen == [["a/one", "a/two"]]

    again = client.post("/api/connections", json=body)
    assert again.status_code == 200
    # nothing new: the probe is not even started (no timing check: it flaked on a busy runner),
    # and the known efforts are kept
    assert len(seen) == 1
    assert again.json()["efforts"]["a/one"] == ["low", "high"]

    # one new model, and only that one is probed
    third = {"id": "opencode", "models": ["a/one", "a/two", "a/three"]}
    assert client.post("/api/connections", json=third).status_code == 200
    assert seen[-1] == ["a/three"]
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["opencode"]
    assert set(table["efforts"]) == {"a/one", "a/two", "a/three"}


def test_a_model_the_probe_gave_no_levels_is_not_probed_again(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """A checked model with no effort levels (Claude's ``sonnet`` alias, 2026-11-18) made
    every save start the agent again, 7-10 s for a change of the default model."""
    seen: list[list[str]] = []

    def probe(request):
        if request["harness"] != "opencode":
            return {"ok": False}
        seen.append(list(request["wanted"]))
        return facts_answer(
            [(model, model) for model in request["wanted"]], efforts={"a/one": ["low", "high"]}
        )

    client = make_client(catalog, tmp_path, probe)
    body = {"id": "opencode", "models": ["a/one", "a/two"]}
    assert client.post("/api/connections", json=body).status_code == 200
    assert seen == [["a/one", "a/two"]]

    again = client.post("/api/connections", json={**body, "default_model": "a/two"})
    assert again.status_code == 200, again.text
    assert len(seen) == 1
    assert again.json()["efforts"] == {"a/one": ["low", "high"]}
    table = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["opencode"]
    assert table["efforts"] == {"a/one": ["low", "high"], "a/two": []}


def test_a_removed_connection_can_be_added_again(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """Removing disables the table; the wizard must be able to bring it back."""
    client = make_client(catalog, tmp_path)
    body = {
        "id": "ds-key",
        "new_connection": True,
        "label": "DeepSeek",
        "harness": "claude-code",
        "endpoint": "https://api.deepseek.com/anthropic",
        "models": ["deepseek-v4.1-flash"],
        "secret": {"command": "printenv DEEPSEEK_API_KEY"},
    }
    assert client.post("/api/connections", json=body).status_code == 200
    assert client.delete("/api/connections/ds-key").status_code == 200
    # the table is still there, disabled: adding it again re-enables it
    again = client.post("/api/connections", json=body)
    assert again.status_code == 200, again.text
    assert "ds-key" in [item["id"] for item in client.get("/api/connections").json()]


def test_adding_over_a_removed_table_stores_the_pasted_key(
    catalog: ConnectionCatalog, tmp_path: Path, connections_file: Path
) -> None:
    """A connection removed earlier (``enabled = false``) and added again from the wizard keeps the
    key: the add must not take the edit path that only moves the base URL.
    """
    from chassis.connections import keyring_store

    connections_file.write_text(
        """
[connections.ds-again]
label = "DeepSeek"
harness = "claude-code"
enabled = false
models = ["m"]
endpoint = "https://api.deepseek.com/anthropic"
""",
        encoding="utf-8",
        newline="\n",
    )
    catalog.refresh()
    client = make_client(catalog, tmp_path)
    response = client.post(
        "/api/connections",
        json={
            "id": "ds-again",
            "new_connection": True,
            "label": "DeepSeek",
            "harness": "claude-code",
            "endpoint": "https://api.deepseek.com/anthropic",
            "models": ["m"],
            "secret": {"keyring": "ds-again"},
            "key": "sk-readded-123",
        },
    )
    assert response.status_code == 200
    saved = tomllib.loads(connections_file.read_text(encoding="utf-8"))["connections"]["ds-again"]
    assert saved["secret"] == {"keyring": "ds-again"}
    assert saved["enabled"] is True
    assert keyring_store.get("ds-again") == "sk-readded-123"


def test_refresh_models_asks_the_agent_again_and_keeps_the_list_when_it_fails(
    catalog: ConnectionCatalog, tmp_path: Path
) -> None:
    """One route asks one connection now; a failed ask is a readable 502."""
    answers = [[("a/one", "One"), ("a/two", "Two")], None]

    def probe(request):
        if request["harness"] != "opencode":
            return {"ok": False}
        models = answers[0] if len(answers) == 1 else answers.pop(0)
        return {"ok": False} if models is None else facts_answer(models)

    client = make_client(catalog, tmp_path, probe)
    assert client.post("/api/connections", json={"id": "opencode"}).status_code == 200

    fresh = client.post("/api/connections/opencode/refresh-models")
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["available_models"] == ["a/one", "a/two"]

    answers[:] = [None]
    failed = client.post("/api/connections/opencode/refresh-models")
    assert failed.status_code == 502
    assert "previous model list is kept" in failed.json()["detail"]
    listed = {row["id"]: row for row in client.get("/api/connections").json()}
    assert listed["opencode"]["available_models"] == ["a/one", "a/two"]

    assert client.post("/api/connections/nope/refresh-models").status_code == 404


def test_an_opencode_provider_list_asked_again_after_an_empty_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = Harness(id="opencode", label="OpenCode", command="opencode")
    api_answers = [
        {"data": []},
        {"data": [{"id": "opencode-go", "name": "OpenCode Go"}]},
    ]
    calls: list[tuple[str, ...]] = []
    sleeps: list[float] = []

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        if "auth" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout="stored\n", stderr="")
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(
            argv, 0, stdout=json.dumps(api_answers.pop(0)), stderr=""
        )

    monkeypatch.setattr(login_module.subprocess, "run", run)
    monkeypatch.setattr(login_module.time, "sleep", sleeps.append)

    login = login_of(harness)

    assert (login.state, login.kind, login.detail) == (
        login_module.OK,
        login_module.PROVIDERS,
        "OpenCode Go",
    )
    assert len(calls) == 2
    assert sleeps == [login_module.LOGIN_API_RETRY_S]


def test_an_opencode_provider_list_empty_three_times_gives_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    sleeps: list[float] = []

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(argv, 0, stdout='{"data": []}', stderr="")

    monkeypatch.setattr(login_module, "_run", run)
    monkeypatch.setattr(login_module.time, "sleep", sleeps.append)

    assert login_module._opencode_providers() == ([], False)
    assert len(calls) == login_module.LOGIN_API_ATTEMPTS == 3
    assert sleeps == [login_module.LOGIN_API_RETRY_S, login_module.LOGIN_API_RETRY_S]


def test_an_opencode_signed_out_answer_is_not_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    sleeps: list[float] = []

    def run(argv, **_kwargs):  # noqa: ANN001, ANN202
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(
            argv, 1, stdout="", stderr="error: OpencodeConsole.SignedOut\n"
        )

    monkeypatch.setattr(login_module, "_run", run)
    monkeypatch.setattr(login_module.time, "sleep", sleeps.append)

    assert login_module._opencode_providers() == ([], True)
    assert len(calls) == 1
    assert sleeps == []
