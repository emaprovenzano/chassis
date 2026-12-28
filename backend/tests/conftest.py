"""Keep every test away from the real user dirs, and never leave a server running."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest

from chassis.core.procs import pid_alive, terminate_tree
from chassis.init import apply as init_apply
from facts_helpers import facts_answer

STARTED: list[Path] = []


def _server_pid(state: Path) -> int | None:
    try:
        return int(json.loads((state / "server.json").read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _stop_server(state: Path) -> None:
    pid = _server_pid(state)
    if pid is None or pid == os.getpid():
        return
    for force in (False, True):
        if not pid_alive(pid):
            return
        try:
            if force:
                terminate_tree(pid, force=True)
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            return
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and pid_alive(pid):
            time.sleep(0.05)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """CI splits a slow system over ``SHARDS`` runners: this one takes every n-th test."""
    items[:] = items[int(os.environ.get("SHARD", "1")) - 1 :: int(os.environ.get("SHARDS", "1"))]


@pytest.fixture(autouse=True)
def no_reverse_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """``HTTPServer`` looks up the name of its own address: 35 s on a macOS runner."""
    monkeypatch.setattr(socket, "getfqdn", lambda name="": name or "localhost")


@pytest.fixture(scope="session", autouse=True)
def isolated_git_config(tmp_path_factory: pytest.TempPathFactory):  # noqa: ANN201
    """Git identity and settings come from this file only: not the developer's, not the runner's.

    Without it a machine that has no git identity (a CI runner) fails every commit the code makes.
    """
    config = tmp_path_factory.mktemp("gitconfig") / "config"
    config.write_text(
        "[user]\n\tname = chassis tests\n\temail = tests@chassis.invalid\n"
        "[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n",
        encoding="utf-8",
        newline="\n",
    )
    patch = pytest.MonkeyPatch()
    patch.setenv("GIT_CONFIG_GLOBAL", str(config))
    patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def isolated_user_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):  # noqa: ANN201
    base = tmp_path_factory.mktemp("userdirs")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(base / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(base / "data"))
    # every path under the user's home that chassis reads or writes is redirected
    # here, and the suite refuses to run if one of them still points at the real thing.
    monkeypatch.setenv("CHASSIS_TEST_ROOT", str(base))
    monkeypatch.setenv("CHASSIS_KEYRING", "memory")
    # A test run may initialise a project only inside the test root or inside the temp
    # folder the tests work in. The app names no folder: the harness does, with pytest's base temp.
    monkeypatch.setattr(init_apply, "TEST_TEMP_DIRS", (str(tmp_path_factory.getbasetemp()),))
    state = base / "state" / "chassis"
    STARTED.append(state)
    yield
    _stop_server(state)  # a detached server started by the test dies with it


FAKE_CLAUDE_FACTS = facts_answer(
    [
        ("claude-opus-5-5", "Opus 5.5"),
        ("claude-sonnet-5-5", "Sonnet 5.5"),
        ("claude-haiku-5-5", "Haiku 5.5"),
    ],
    fork=True,
)


@pytest.fixture(autouse=True)
def harness_commands_are_on_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The commands the built-in harnesses require exist (as empty stubs), on any machine.

    A runner has no ``claude`` or ``npm``; the sessions in the tests talk to a fake agent anyway,
    so only the availability check needs to find them. Nothing here ever runs a stub.
    """
    stubs = tmp_path_factory.mktemp("stubs")
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("claude", "npx", "node", "npm", "opencode", "codex"):
        stub = stubs / f"{name}{suffix}"
        stub.write_bytes(b"")
        stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}")


@pytest.fixture(autouse=True)
def harnesses_are_faked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never start a real agent to ask what it can do: Claude Code answers, the rest do not."""
    from chassis.connections import catalog
    from chassis.connections.facts import FactsCache

    def runner(request: dict) -> dict:
        if request["harness"] != "claude-code":
            return {"ok": False}
        # A connection that lists its own models asks the agent about exactly those (its own
        # endpoint): the fixture answers with them, as a real probe of that server would.
        wanted = [str(model) for model in request.get("wanted") or ()]
        if wanted:
            return facts_answer([(model, model) for model in wanted], fork=True)
        return FAKE_CLAUDE_FACTS

    monkeypatch.setattr(catalog, "_DEFAULT_FACTS", FactsCache(runner=runner))


@pytest.fixture(autouse=True)
def model_refresh_runs_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    """The background model refresh runs inline, so a test sees the lists without waiting."""
    from chassis.connections.catalog import ConnectionCatalog

    monkeypatch.setattr(
        ConnectionCatalog, "refresh_models_in_background", lambda self: self.refresh_models()
    )


@pytest.fixture(autouse=True)
def the_cli_update_check_never_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The agents' own CLIs and the npm registry are never asked in a test."""
    from chassis.engines.updates import HarnessUpdates

    monkeypatch.setattr(HarnessUpdates, "start", lambda self: None)


@pytest.fixture(autouse=True)
def login_checks_never_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The login checks never run the real agent commands.

    ``opencode api`` could leave a real ``opencode serve`` alive. The login state is "unknown",
    unless the test fakes ``subprocess.run`` itself.
    """
    from chassis.connections import login

    real_run, check = subprocess.run, login._run
    monkeypatch.setattr(
        login, "_run", lambda argv: None if subprocess.run is real_run else check(argv)
    )


@pytest.fixture(autouse=True)
def real_user_files_are_out_of_reach() -> None:
    """Fail loudly if a test is about to use the user's real config or state folder."""
    from chassis.connections import keyring_store
    from chassis.core import userdirs

    keyring_store.reset()  # a test starts with an empty (in-memory) keyring
    userdirs.check_test_isolation(
        {
            "config dir": userdirs.config_dir(),
            "state dir": userdirs.state_dir(),
            "connections file": userdirs.connections_file(),
        }
    )
    assert os.environ.get("CHASSIS_KEYRING") == "memory"


@pytest.fixture(autouse=True)
def no_ui_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test never rebuilds the packaged UI: slow, and it would hide a stale build.

    ``chassis start`` rebuilds the UI when it runs from a checkout with newer FE sources; the
    tests of that rule call the real function themselves (``tests/test_buildui.py``).
    """
    from chassis import buildui

    monkeypatch.setattr(buildui, "maybe_build", lambda **_kwargs: None)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """No server started by the suite may outlive it."""
    leaked = [pid for state in STARTED if (pid := _server_pid(state)) and pid_alive(pid)]
    for state in STARTED:
        _stop_server(state)
    if leaked:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        print(f"\nLEAKED chassis servers (killed): {leaked}")
