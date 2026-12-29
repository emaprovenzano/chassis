"""The smart `chassis` command: registration, the init question, login, detached server."""

from __future__ import annotations

import http.server
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from chassis import appcheck, cli, window
from chassis.commands import launcher
from chassis.core import userdirs
from chassis.core.auth import BROWSER_CODE_TTL_S, CodeStore, SessionStore, digest
from chassis.core.security import IDENTITY_PATH
from chassis.init import plan as init_plan
from chassis.projects.repository import ProjectRegistry, memory_id_of
from identity import KEY, IdentityHandler, proving_server


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())


@pytest.fixture()
def reg() -> ProjectRegistry:
    return ProjectRegistry(userdirs.projects_file())


def initialised(base: Path, name: str = "proj") -> Path:
    root = base / name
    (root / ".chassis").mkdir(parents=True)
    (root / ".chassis" / "chassis.toml").write_text(
        f'name = "{name}"\n\n[project]\nid = "test-launch-1"\n', encoding="utf-8", newline="\n"
    )
    (root / "src").mkdir()
    return root


def git_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def project_with_id(base: Path, name: str, ident: str) -> Path:
    root = base / name
    meta = root / ".chassis"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        f'name = "{name}"\n\n[project]\nid = "{ident}"\n', encoding="utf-8", newline="\n"
    )
    return root


def test_a_moved_project_is_found_by_its_memory_id_and_the_registry_follows_it(
    reg: ProjectRegistry, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ident = "11111111-1111-4111-8111-111111111111"
    root = project_with_id(tmp_path, "shop", ident)
    entry = reg.add(root)
    assert entry.memory_id == ident and entry.id != ident
    moved = tmp_path / "elsewhere" / "renamed"
    moved.parent.mkdir()
    root.rename(moved)

    found = launcher.find_project(reg, None, moved)

    assert found is not None and found.id == entry.id
    assert found.path == moved.resolve()
    assert reg.get(entry.id).path == moved.resolve()
    out = capsys.readouterr().out
    assert "project moved" in out
    assert f"{root.resolve()} -> {moved.resolve()}" in out

    assert launcher.find_project(reg, None, moved) == found  # already updated: says nothing
    assert capsys.readouterr().out == ""


def test_an_entry_keeps_its_id_and_reads_the_project_id_from_its_folder(
    reg: ProjectRegistry, tmp_path: Path
) -> None:
    ident = "22222222-2222-4222-8222-222222222222"
    root = project_with_id(tmp_path, "shop", ident)
    reg.path.parent.mkdir(parents=True, exist_ok=True)
    reg.path.write_text(
        f'[[projects]]\nid = "shop-abcdef"\nname = "shop"\npath = \'{root}\'\n',
        encoding="utf-8",
        newline="\n",
    )
    before = reg.path.read_text(encoding="utf-8")

    entry = reg.list()[0]

    assert entry.id == "shop-abcdef"  # a registry id stored by an older chassis is not rewritten
    assert entry.memory_id is None
    assert memory_id_of(entry) == ident  # read from the folder it still has
    found = reg.find(root)
    assert found is not None and found.kind == "same" and found.entry == entry
    assert reg.path.read_text(encoding="utf-8") == before  # reading never writes


def test_a_registered_folder_is_opened_and_an_unregistered_one_is_not(
    reg: ProjectRegistry, tmp_path: Path
) -> None:
    root = initialised(tmp_path)

    assert launcher.find_project(reg, None, root / "src") is None  # initialised, not registered
    assert reg.list() == []

    entry = reg.add(root)
    assert launcher.find_project(reg, None, root / "src") == entry
    assert launcher.find_project(reg, root, tmp_path) == entry  # --root works the same


def test_an_uninitialised_git_repo_is_neither_offered_nor_registered(
    reg: ProjectRegistry, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = git_repo(tmp_path / "shop")
    (tmp_path / "plain").mkdir()

    assert launcher.find_project(reg, None, repo) is None
    assert launcher.find_project(reg, None, tmp_path / "plain") is None
    assert not (repo / ".chassis").exists() and reg.list() == []
    assert capsys.readouterr().out == ""


def test_open_ui_hands_the_clean_url_and_lets_the_window_log_in(
    reg: ProjectRegistry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = reg.add(initialised(tmp_path))
    opened: list[tuple[str, bool, bool]] = []
    monkeypatch.setattr(
        launcher,
        "open_url",
        lambda url, window, *, login: opened.append((url, window, login)),
    )

    shown = launcher.open_ui(8765, entry, browser=False)

    assert shown == f"http://chassis.localhost:8765/p/{entry.id}"
    assert opened == [(shown, True, True)]  # clean URL: the window makes its own code
    home = launcher.open_ui(8765, None, browser=True)
    assert home == "http://chassis.localhost:8765/" and opened[1] == (home, False, True)


def test_no_browser_issues_no_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "open_url", lambda *_a, **_k: pytest.fail("opened"))
    assert (
        launcher.open_ui(8765, None, browser=False, login=False) == "http://chassis.localhost:8765/"
    )
    assert not (userdirs.state_dir() / "login-codes").exists()


def test_the_browser_path_gets_a_code_in_its_url_that_redeems_once() -> None:
    from urllib.parse import parse_qsl, urlsplit

    calls: list[list[str]] = []
    used = window.open_url(
        "http://chassis.localhost:8765/",
        False,
        login=True,
        which=lambda name: f"/usr/bin/{name}" if name == "xdg-open" else None,
        spawn=lambda argv: calls.append(argv) or True,
        platform="linux",
    )

    assert used == "default" and len(calls) == 1
    opened = urlsplit(calls[0][1])
    code = dict(parse_qsl(opened.query))["code"]
    expires = float(
        (userdirs.state_dir() / "login-codes" / digest(code)).read_text(encoding="utf-8")
    )
    assert 15 < expires - time.time() <= BROWSER_CODE_TTL_S + 1
    store = CodeStore(userdirs.state_dir())
    assert store.redeem(code) is True
    assert store.redeem(code) is False


def test_a_refused_stop_leaves_no_new_session_behind(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    state = userdirs.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    store = SessionStore(state)
    browser = store.create(kind="browser", label="this browser")
    before = json.loads((state / "sessions.json").read_text(encoding="utf-8"))
    fake = _FakeServer(WORKING)
    try:
        assert launcher.stop() == launcher.EXIT_ERROR  # the agent is working: nothing stops
    finally:
        fake.close()
    capsys.readouterr()
    assert json.loads((state / "sessions.json").read_text(encoding="utf-8")) == before
    assert store.valid(browser) is True


def _app_way_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher.appwindow, "available", lambda: True)


def test_missing_app_libraries_stop_chassis_before_the_server_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _app_way_in(monkeypatch)
    row = ("error", "app", "missing system libraries: libxkbcommon.so.0")
    monkeypatch.setattr(appcheck, "preflight", lambda: row)
    monkeypatch.setattr(launcher, "ensure_server", lambda *_a, **_k: pytest.fail("server started"))

    assert launcher.launch(None, None, cwd=tmp_path) == 1
    assert "libxkbcommon.so.0" in capsys.readouterr().err
    monkeypatch.setattr(launcher, "running_port", lambda _state: 8765)
    assert launcher.open_running(None, browser=False, cwd=tmp_path) == 1


@pytest.mark.parametrize("flags", [{"browser": True}, {"no_browser": True}])
def test_the_preflight_is_for_the_app_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: dict[str, bool]
) -> None:
    _app_way_in(monkeypatch)
    monkeypatch.setattr(appcheck, "preflight", lambda: pytest.fail("checked"))
    monkeypatch.setattr(launcher, "ensure_server", lambda *_a, **_k: 8765)
    monkeypatch.setattr(launcher, "open_url", lambda url, window, **_k: None)
    assert launcher.launch(None, None, cwd=tmp_path, **flags) == 0


def _app_dies(url: str, app: bool, **_k: object) -> str:
    raise window.OpenFailed(
        "the app process exited (code 1): ImportError: libGL.so.1", url, app=True
    )


def test_an_app_that_dies_stops_the_server_chassis_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ports = iter([None, 8765])  # not running before, running after ensure_server
    stopped: list[bool] = []
    monkeypatch.setattr(launcher, "running_port", lambda _state: next(ports))
    monkeypatch.setattr(launcher, "ensure_server", lambda *_a, **_k: 8765)
    monkeypatch.setattr(launcher, "open_url", _app_dies)
    monkeypatch.setattr(launcher, "stop", lambda force=False: stopped.append(force) or 0)

    assert launcher.launch(None, None, cwd=tmp_path) == 1
    err = capsys.readouterr().err
    assert "libGL.so.1" in err and "chassis --browser" in err and stopped == [True]


def test_an_app_that_dies_leaves_a_server_that_was_already_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(launcher, "running_port", lambda _state: 8765)
    monkeypatch.setattr(launcher, "open_url", _app_dies)
    monkeypatch.setattr(launcher, "stop", lambda force=False: pytest.fail("stopped"))
    assert launcher.launch(None, None, cwd=tmp_path) == 1
    assert launcher.open_running(None, browser=False, cwd=tmp_path) == 1
    assert "chassis --browser" in capsys.readouterr().err


def test_no_browser_prints_the_address_with_the_code_and_no_ok(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_browser(url: str, app: bool, **_k: object) -> str:
        raise window.OpenFailed("no browser could be opened here", f"{url}?code=abc", app=False)

    monkeypatch.setattr(launcher, "running_port", lambda _state: 8765)
    monkeypatch.setattr(launcher, "open_url", no_browser)
    monkeypatch.setattr(launcher, "stop", lambda force=False: pytest.fail("stopped"))

    assert launcher.open_running(None, browser=True, cwd=tmp_path) == 1
    out = capsys.readouterr().out
    assert "ok " not in out
    # the address is alone on its line, so it can be copied whole
    assert any(line.startswith("http://chassis.localhost:8765/?code=") for line in out.split("\n"))


def test_open_app_without_a_server_starts_it_and_plain_open_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[int | None] = []
    monkeypatch.setattr(launcher, "running_port", lambda _state: None)
    monkeypatch.setattr(launcher, "ensure_server", lambda port, **_k: started.append(port) or 8765)
    monkeypatch.setattr(launcher, "find_project", lambda *args, **kwargs: None)
    monkeypatch.setattr(launcher, "open_ui", lambda *args, **kwargs: "http://x/")

    assert cli.main(["open", "--app"]) == cli.EXIT_OK
    assert started == [None]
    started.clear()
    assert cli.main(["open"]) == cli.EXIT_NOT_RUNNING
    assert started == []


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_chassis_starts_the_server_once_and_stop_ends_it(
    reg: ProjectRegistry, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    root = initialised(tmp_path)
    reg.add(root)  # opening never registers
    port = free_port()
    opened: list[str] = []
    monkeypatch.setattr(launcher, "open_url", lambda url, window, **_k: opened.append(url))
    try:
        assert cli.main(["--root", str(root), "--port", str(port)]) == 0
        entry = reg.list()[0]
        assert launcher.running_port(userdirs.state_dir()) == port
        out = capsys.readouterr().out
        assert f"http://chassis.localhost:{port}/p/{entry.id}" in out and "code" not in out

        # a second `chassis` finds the running server instead of starting another one
        assert cli.main(["--root", str(root), "--port", str(free_port())]) == 0
        assert launcher.running_port(userdirs.state_dir()) == port
        assert len(opened) == 2 and len(reg.list()) == 1
        assert opened[0] == f"http://chassis.localhost:{port}/p/{entry.id}"  # no code in it

        assert cli.main(["status"]) == 0
        assert "projects  1  proj" in capsys.readouterr().out
        # a code logs in on the real server
        import http.client

        code = CodeStore(userdirs.state_dir()).issue()
        conn = http.client.HTTPConnection("127.0.0.1", port)
        conn.request("GET", f"/?code={code}")
        response = conn.getresponse()
        assert response.status == 303 and response.getheader("location") == "/"
        assert "chassis_token_" in (response.getheader("set-cookie") or "")
    finally:
        cli.main(["stop"])
    assert launcher.running_port(userdirs.state_dir()) is None
    log = (userdirs.state_dir() / "server.log").read_text(encoding="utf-8")
    assert "code=" not in log and "token" not in log.lower().replace("token.sha256", "")


@pytest.mark.parametrize("command", ["launch", "open"])
def test_the_command_only_opens_and_never_asks_or_registers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    repo = git_repo(tmp_path / "shop")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail(f"asked: {q}"))
    monkeypatch.setattr(launcher, "ensure_server", lambda port, **_kwargs: 8765)
    monkeypatch.setattr(launcher, "running_port", lambda _state: 8765)
    monkeypatch.setattr(launcher, "open_url", lambda url, window, **_k: None)

    if command == "launch":
        assert launcher.launch(None, None, cwd=repo) == 0
    else:
        assert launcher.open_running(None, browser=False, cwd=repo) == 0

    assert not (repo / ".chassis").exists() and launcher.registry().list() == []


# -- status, stop and what the state files say ------------------------------


def test_server_facts_without_a_server() -> None:
    assert launcher.server_facts() == {"running": False}


def test_server_facts_report_pid_port_uptime_and_url() -> None:
    import time

    from chassis.window import write_server_file

    try:
        with proving_server() as port:
            write_server_file(userdirs.state_dir(), port, started_at=time.time() - 90, key=KEY)
            facts = launcher.server_facts()
    finally:
        # the file carries this process' pid: leaving it would look like a leaked server
        (userdirs.state_dir() / "server.json").unlink(missing_ok=True)
    assert facts["running"] is True and facts["port"] == port
    assert facts["pid"] == __import__("os").getpid()
    assert 89 <= float(facts["uptime_s"]) <= 120
    assert facts["url"] == f"http://chassis.localhost:{port}/"


def test_status_says_it_is_not_running_and_exits_3(capsys: pytest.CaptureFixture[str]) -> None:
    assert launcher.status() == launcher.EXIT_NOT_RUNNING
    assert "not running" in capsys.readouterr().out


def test_stop_with_nothing_running_is_a_success(capsys: pytest.CaptureFixture[str]) -> None:
    assert launcher.stop() == launcher.EXIT_OK
    assert "was not running" in capsys.readouterr().out


def test_start_writes_the_log_level_to_the_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``chassis start -v`` is remembered in config.toml as ``verbose``."""
    import tomllib

    from chassis.core import userdirs

    config = userdirs.config_dir() / "config.toml"
    seen: list[str | None] = []

    def fake_ensure(port, **kwargs):
        seen.append(kwargs.get("log_level"))
        return 8765

    monkeypatch.setattr(launcher, "ensure_server", fake_ensure)
    monkeypatch.setattr(launcher, "find_project", lambda *args, **kwargs: None)
    monkeypatch.setattr(launcher, "open_ui", lambda *args, **kwargs: "http://x/")

    assert launcher.launch(None, None, log_level="verbose", no_browser=True) == 0
    assert seen == ["verbose"]
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    assert data["server"]["log_level"] == "verbose"
    # the server logs at the most detailed level, today's ai_supp
    assert userdirs.server_log_level() == "ai_supp"


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM handlers do not run on Windows")
def test_stop_waits_for_the_server_process_not_only_for_its_port(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The port closes first; the engines are closed after it."""
    port = free_port()
    code = (
        "import http.server, signal, socket, sys, time\n"
        "socket.getfqdn = str\n"  # no reverse DNS, as in conftest.py
        "from identity import IdentityHandler\n"
        f"s = http.server.HTTPServer(('127.0.0.1', {port}), IdentityHandler)\n"
        "def stop(*_):\n"
        "    s.server_close(); time.sleep(1.5); sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        "print('up', flush=True)\n"
        "s.serve_forever()\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        cwd=Path(__file__).parent,
    )
    try:
        assert process.stdout is not None and process.stdout.readline().strip() == "up"
        state = userdirs.state_dir()
        state.mkdir(parents=True, exist_ok=True)
        (state / "server.json").write_text(
            json.dumps({"port": port, "pid": process.pid, "started_at": time.time(), "key": KEY}),
            encoding="utf-8",
            newline="\n",
        )
        started = time.monotonic()
        assert launcher.stop() == launcher.EXIT_OK
        took = time.monotonic() - started
        assert process.poll() is not None, "stop returned while the server was still closing"
        assert took >= 1.0
    finally:
        process.kill()
        process.wait()


def test_stop_asks_the_server_to_shut_down_through_its_api() -> None:
    seen: list[tuple[str, str]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen.append((self.path, self.headers.get("Cookie", "")))
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        assert launcher._ask_shutdown(httpd.server_port, False, "sid=abc") == (202, [])
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert seen == [("/api/server/shutdown", "sid=abc")]


def test_ask_shutdown_is_none_when_nothing_listens() -> None:
    assert launcher._ask_shutdown(free_port(), False, "sid=abc") is None


class _FakeServer:
    """A server that answers the shutdown call like chassis: 409 with sessions until forced."""

    def __init__(self, sessions: list[dict[str, str]]) -> None:
        self.paths: list[str] = []
        outer = self
        self.process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])

        class Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, status: int, body: dict | None = None) -> None:
                data = json.dumps(body or {}).encode()
                self.send_response(status)
                self.send_header("Set-Cookie", "sid=abc; HttpOnly")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.path.startswith(IDENTITY_PATH):
                    IdentityHandler.do_GET(self)
                    return
                self._send(
                    200,
                    {
                        "sessions": sessions,
                        "stopping": {"phase": "extracting", "done": 1, "total": 3},
                    },
                )

            def do_POST(self) -> None:
                outer.paths.append(self.path)
                if sessions and "force" not in self.path:
                    self._send(409, {"sessions": sessions})
                    return
                self._send(202)
                outer.process.kill()

            def log_message(self, *_: object) -> None:
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        state = userdirs.state_dir()
        state.mkdir(parents=True, exist_ok=True)
        (state / "server.json").write_text(
            json.dumps(
                {
                    "port": self.httpd.server_port,
                    "pid": self.process.pid,
                    "started_at": time.time(),
                    "key": KEY,
                }
            ),
            encoding="utf-8",
        )

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.process.kill()
        self.process.wait()


WORKING = [{"id": "S-1", "title": "Fix it", "project": "p"}]


def test_stop_refuses_without_a_terminal_and_names_force(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    fake = _FakeServer(WORKING)
    try:
        assert launcher.stop() == launcher.EXIT_ERROR
        assert fake.process.poll() is None
        out = capsys.readouterr().out
        assert "Session Fix it (S-1) is working" in out and "--force" in out
        assert launcher.stop(force=True) == launcher.EXIT_OK
        assert fake.paths[-1].endswith("?force=true")
    finally:
        fake.close()


def test_stop_asks_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["n", "y"])
    prompts: list[str] = []
    monkeypatch.setattr("builtins.input", lambda text: (prompts.append(text), next(answers))[1])
    fake = _FakeServer(WORKING)
    try:
        assert launcher.stop() == launcher.EXIT_ERROR  # no: nothing stops
        assert fake.process.poll() is None
        assert launcher.stop() == launcher.EXIT_OK  # yes: forced
        assert prompts == ["Stop anyway? They will be closed forcibly [y/N] "] * 2
        assert fake.paths[-1].endswith("?force=true")
    finally:
        fake.close()


def test_stop_shows_the_steps_until_the_server_is_gone(capsys: pytest.CaptureFixture[str]) -> None:
    fake = _FakeServer([])
    try:
        assert launcher.stop() == launcher.EXIT_OK
    finally:
        fake.close()
    assert fake.paths == ["/api/server/shutdown"]


def test_start_prints_the_inotify_warning_when_instances_are_few(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    row = ("warn", "system", "only 3 of 128 instances free: agents can hang at start")
    monkeypatch.setattr(launcher, "running_port", lambda _state: None)
    monkeypatch.setattr(launcher, "ensure_server", lambda *_a, **_k: 8765)
    monkeypatch.setattr(launcher, "open_ui", lambda *args, **kwargs: "http://x/")
    monkeypatch.setattr(launcher.inotify, "row", lambda: row)

    assert launcher.launch(None, None, cwd=tmp_path, no_browser=True) == 0
    out = capsys.readouterr().out
    assert "only 3 of 128 instances free" in out


def test_start_says_nothing_when_enough_inotify_instances_are_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    row = ("ok", "system", "enough file watchers for the agents (125 of 128 free)")
    monkeypatch.setattr(launcher, "running_port", lambda _state: None)
    monkeypatch.setattr(launcher, "ensure_server", lambda *_a, **_k: 8765)
    monkeypatch.setattr(launcher, "open_ui", lambda *args, **kwargs: "http://x/")
    monkeypatch.setattr(launcher.inotify, "row", lambda: row)

    assert launcher.launch(None, None, cwd=tmp_path, no_browser=True) == 0
    out = capsys.readouterr().out
    assert "file watchers" not in out and "instances free" not in out


def test_start_detached_runs_chassis_without_the_current_folder_on_sys_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        launcher.subprocess,
        "Popen",
        lambda argv, **kwargs: seen.update(argv=argv, kwargs=kwargs) or SimpleNamespace(pid=1),
    )
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    launcher.start_detached(None)

    assert seen["argv"] == [sys.executable, "-P", "-m", "chassis.cli", "serve"]
    assert seen["kwargs"]["cwd"] == userdirs.neutral_dir()
