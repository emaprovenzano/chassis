"""Whether the agents' own CLIs have a new version, and the update itself.

The check reads the installed version from the CLI (``claude --version``) and the published one
from the npm registry, then decides how the CLI was installed (npm, Homebrew, or its own
updater) from its real path. Only the CLIs the user installs are checked; the ACP adapters
chassis pins are updated with chassis.

The results stay in memory: a failed check (offline, a timeout) is logged with a code and leaves
the last answer. The update runs as an argument list, never through a shell, writes its output to
``<state>/logs/update-<id>.log`` and is never killed on a timeout (an installer cut in the middle
breaks the CLI).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..core import logs, userdirs
from ..core.timeutil import now_iso
from .harnesses import Harness, HarnessTable

MAX_ANSWER = 1024 * 1024  # one version of a package; a longer answer is not JSON any more
CHECK_TIMEOUT_S = 5.0
#: The check runs once at server start and then once a day while the server runs.
CHECK_EVERY_S = 24 * 60 * 60
REGISTRY_LATEST = "https://registry.npmjs.org/{package}/latest"
USER_AGENT = "chassis"
VERSION = re.compile(r"\d+\.\d+\.\d+")
#: The install methods chassis may run itself; `npm_admin` and `unknown` are shown, never run.
UPDATABLE_METHODS = ("npm", "brew", "native")


class HarnessUpdateError(RuntimeError):
    """An update that cannot start: the code the UI translates, with its parameters."""

    def __init__(self, code: str, params: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.params = params or {}


class UnknownHarness(RuntimeError):
    """No harness row has this id."""


@dataclass
class UpdateState:
    """The last check of one CLI, and the state of its update run."""

    harness: str
    label: str
    installed: str | None = None
    latest: str | None = None
    available: bool = False
    #: ``npm``, ``brew``, ``native``, ``npm_admin`` (a sudo command, shown but never run) or
    #: ``unknown`` (no button).
    method: str = "unknown"
    command: list[str] = field(default_factory=list)
    checked_at: str | None = None
    #: ``idle``, ``running``, ``done`` or ``failed``.
    status: str = "idle"
    exit_code: int | None = None
    log_path: str | None = None


def _answer(state: UpdateState) -> tuple[Any, ...]:
    """What a check found: two checks with the same tuple are the same answer for the UI."""
    return state.installed, state.latest, state.available, state.method, tuple(state.command)


def npm_latest(package: str) -> str | None:
    """The latest published version of an npm package, with no auth and a chassis User-Agent."""
    request = urllib.request.Request(
        REGISTRY_LATEST.format(package=package),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=CHECK_TIMEOUT_S) as response:
        document = json.loads(response.read(MAX_ANSWER).decode("utf-8", "replace"))
    version = document.get("version") if isinstance(document, dict) else None
    return version if isinstance(version, str) and VERSION.search(version) else None


def installed_version(harness: Harness) -> str | None:
    """The first ``x.y.z`` the CLI prints for its version, or ``None`` when it cannot be read."""
    try:
        done = subprocess.run(
            [harness.cli, *harness.version_args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CHECK_TIMEOUT_S,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = VERSION.search(done.stdout + "\n" + done.stderr)
    return match.group(0) if match is not None else None


def npm_package_for(harness: Harness, installed: str | None) -> str:
    """The package to compare against: the one for the installed major, else the row's default."""
    parts = _parts(installed)
    if parts is not None:
        package = harness.npm_packages.get(str(parts[0]))
        if package:
            return package
    return harness.npm_package


def update_command(harness: Harness, installed: str | None) -> tuple[str, list[str]]:
    """How the CLI was installed, and the argument list that updates it."""
    package_name = npm_package_for(harness, installed)
    real = os.path.realpath(shutil.which(harness.cli) or "").replace("\\", "/")
    if "/node_modules/" in real and package_name:
        package = f"{package_name}@latest"
        command = ["npm", "install", "-g", package]
        # The global node_modules that holds the package (two levels down for @scope/name).
        modules = real[: real.index("/node_modules/") + len("/node_modules")]
        if os.access(modules, os.W_OK):
            return "npm", command
        # Installed for the whole machine: the command needs sudo, so chassis never runs it.
        return "npm_admin", ["sudo", *command]
    if "/Cellar/" in real or "/homebrew/" in real:
        return "brew", ["brew", "upgrade", harness.cli]
    if harness.update_native:
        return "native", list(harness.update_native)
    return "unknown", []


def is_newer(latest: str | None, installed: str | None) -> bool:
    """Whether *latest* is a greater semver than *installed*; unreadable versions never are."""
    left, right = _parts(latest), _parts(installed)
    return left is not None and right is not None and left > right


def _parts(version: str | None) -> tuple[int, int, int] | None:
    match = VERSION.search(version or "")
    if match is None:
        return None
    major, minor, patch = match.group(0).split(".")
    return int(major), int(minor), int(patch)


class HarnessUpdates:
    """The in-memory result of the update check, and the update runs in flight."""

    def __init__(
        self,
        harnesses: HarnessTable,
        *,
        state_dir: Path,
        on_updated: Callable[[str], Any] | None = None,
        fetch_latest: Callable[[str], str | None] = npm_latest,
    ) -> None:
        self._harnesses = harnesses
        self._logs_dir = Path(state_dir) / "logs"
        self._on_updated = on_updated
        self._fetch_latest = fetch_latest
        self._states: dict[str, UpdateState] = {}
        self._running: set[str] = set()
        #: Bumped when a check stores a new answer or an update run changes state:
        #: the event stream carries it, so the UI hears the first check that starts with the server.
        self._version = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        """Check now in the background, then once a day while the server runs."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="chassis-updates", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        self.check_all()
        while not self._stop.wait(CHECK_EVERY_S):
            self.check_all()

    # -- reading ---------------------------------------------------------

    @property
    def version(self) -> int:
        """Changes when a check stores another answer or an update run starts, ends or fails."""
        with self._lock:
            return self._version

    def results(self) -> list[UpdateState]:
        """The last answer of every harness that was checked, in the table's order."""
        with self._lock:
            return [
                replace(self._states[harness.id], command=list(self._states[harness.id].command))
                for harness in self._harnesses.list()
                if harness.id in self._states
            ]

    def check_all(self) -> None:
        for harness in self._harnesses.list():
            self.check(harness)

    def check(self, harness: Harness) -> UpdateState | None:
        """One harness, now (blocking: run it in a thread); a failure keeps the last answer."""
        if not harness.cli or shutil.which(harness.cli) is None:
            return None
        installed = installed_version(harness)
        package_name = npm_package_for(harness, installed)
        try:
            latest = self._fetch_latest(package_name) if package_name else None
        except Exception as exc:  # noqa: BLE001 - offline or a timeout keeps the last answer
            logs.event(
                "engines",
                "updates.registry_failed",
                level=logging.INFO,
                harness=harness.id,
                error=str(exc),
            )
            latest = None
        if installed is None or latest is None:
            logs.event(
                "engines",
                "updates.check_failed",
                level=logging.INFO,
                harness=harness.id,
                installed=installed or "unknown",
                latest=latest or "unknown",
            )
            return None
        method, command = update_command(harness, installed)
        with self._lock:
            current = self._states.get(harness.id)
            state = UpdateState(
                harness=harness.id,
                label=harness.label,
                installed=installed,
                latest=latest,
                available=is_newer(latest, installed),
                method=method,
                command=command,
                checked_at=now_iso(),
                # The last update run survives a check (done/failed, its log and exit code).
                status=current.status if current is not None else "idle",
                exit_code=current.exit_code if current is not None else None,
                log_path=current.log_path if current is not None else None,
            )
            # A new answer moves the version; the same one (the daily check) does not.
            if current is None or _answer(current) != _answer(state):
                self._version += 1
            self._states[harness.id] = state
            return replace(state, command=list(state.command))

    # -- updating --------------------------------------------------------

    def start_update(self, harness_id: str) -> UpdateState:
        """Start the updater of one harness in the background; the answer says it is running."""
        harness = self._harnesses.find(harness_id)
        if harness is None:
            raise UnknownHarness(harness_id)
        with self._lock:
            state = self._states.get(harness_id)
            if state is None or not state.command or state.method not in UPDATABLE_METHODS:
                raise HarnessUpdateError("update_unknown_method", {"agent": harness.label})
            if harness_id in self._running:
                raise HarnessUpdateError("update_running", {"agent": harness.label})
            self._running.add(harness_id)
            log_path = self._logs_dir / f"update-{harness_id}.log"
            state.status = "running"
            state.exit_code = None
            state.log_path = str(log_path)
            self._version += 1
            running = replace(state, command=list(state.command))
            command = list(state.command)
        threading.Thread(
            target=self._run,
            args=(harness, command, log_path),
            name=f"chassis-update-{harness_id}",
            daemon=True,
        ).start()
        return running

    def _run(self, harness: Harness, command: list[str], log_path: Path) -> None:
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        code = 1
        try:
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"$ {' '.join(command)}\n")
                log.flush()
                # No timeout: an installer cut in the middle breaks the CLI.
                code = subprocess.run(
                    command, stdout=log, stderr=subprocess.STDOUT, check=False
                ).returncode
        except OSError as exc:
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"could not run the updater: {exc}\n")
            logs.event(
                "engines",
                "updates.run_failed",
                level=logging.WARNING,
                harness=harness.id,
                error=str(exc),
            )
        status = "done" if code == 0 else "failed"
        with self._lock:
            self._running.discard(harness.id)
            state = self._states.get(harness.id)
            if state is not None:
                state.status = status
                state.exit_code = code
                self._version += 1
        if code != 0:
            logs.event(
                "engines",
                "updates.failed",
                level=logging.WARNING,
                harness=harness.id,
                exit_code=code,
                log=str(log_path),
            )
            return
        # The CLI answered its new version: remember it and ask every connection of it again.
        self.check(harness)
        self._tell_updated(harness.id)

    def _tell_updated(self, harness_id: str) -> None:
        if self._on_updated is None:
            return
        try:
            self._on_updated(harness_id)
        except Exception as exc:  # noqa: BLE001 - one failed refresh never loses the update
            logs.event(
                "engines",
                "updates.refresh_failed",
                level=logging.WARNING,
                harness=harness_id,
                error=str(exc),
            )
