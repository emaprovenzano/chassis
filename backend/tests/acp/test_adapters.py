"""The ACP adapter is installed once from a pinned package, never through npx."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest

from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.wizard import check_harness
from chassis.core.procs import ExecutableNotFound
from chassis.engines import adapters
from chassis.engines.acp_common import AcpStartError
from chassis.engines.adapters import adapter_command, adapter_dir, ensure_adapter, installed_bin
from chassis.engines.base import EngineConfig
from chassis.engines.harnesses import Harness, load_harnesses
from chassis.engines.profiles import pick_profile

PACKAGE = "@agentclientprotocol/claude-agent-acp@0.97.0"
HARNESS = Harness(
    id="claude-code",
    label="Claude Code",
    command="claude-agent-acp",
    package=PACKAGE,
    via="npm",
    profile="claude",
)


class FakeNpm:
    """Stands for ``npm install``: writes the bin where npm would, counts the calls."""

    def __init__(
        self, harness: Harness = HARNESS, *, returncode: int = 0, stderr: str = ""
    ) -> None:
        self.harness = harness
        self.returncode = returncode
        self.stderr = stderr
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        time.sleep(0.1)  # long enough for a second start to arrive while this one installs
        if self.returncode == 0:
            bins = adapter_dir(self.harness) / "node_modules" / ".bin"
            bins.mkdir(parents=True, exist_ok=True)
            name = self.harness.command + (".cmd" if os.name == "nt" else "")
            (bins / name).write_text("", encoding="utf-8")
            (bins / name).chmod(0o755)
        return subprocess.CompletedProcess(argv, self.returncode, "", self.stderr)


@pytest.fixture()
def npm(monkeypatch: pytest.MonkeyPatch) -> FakeNpm:
    fake = FakeNpm()
    monkeypatch.setattr(adapters, "resolve_executable", lambda command: command)
    monkeypatch.setattr(adapters.subprocess, "run", fake)
    return fake


def test_the_adapter_is_installed_once_and_reused(npm: FakeNpm) -> None:
    async def scenario() -> None:
        await ensure_adapter(HARNESS)
        await ensure_adapter(HARNESS)

    assert installed_bin(HARNESS) is None
    asyncio.run(scenario())

    assert len(npm.calls) == 1
    argv = npm.calls[0]
    assert argv[1:3] == ["install", "--prefix"] and argv[3] == str(adapter_dir(HARNESS))
    assert {"--omit=optional", "--no-audit", "--no-fund", PACKAGE} <= set(argv)
    assert adapter_dir(HARNESS).parent.parent == Path(os.environ["XDG_DATA_HOME"]) / "chassis"
    assert adapter_command(HARNESS) == installed_bin(HARNESS)


def test_two_first_starts_together_install_once(npm: FakeNpm) -> None:
    async def scenario() -> None:
        await asyncio.gather(*(ensure_adapter(HARNESS) for _ in range(4)))

    asyncio.run(scenario())

    assert len(npm.calls) == 1


def test_a_new_pinned_version_installs_next_to_the_old_one(
    npm: FakeNpm, monkeypatch: pytest.MonkeyPatch
) -> None:
    newer = replace(HARNESS, package="@agentclientprotocol/claude-agent-acp@0.98.0")
    second = FakeNpm(newer)
    asyncio.run(ensure_adapter(HARNESS))
    monkeypatch.setattr(adapters.subprocess, "run", second)
    asyncio.run(ensure_adapter(newer))

    assert len(second.calls) == 1
    assert adapter_dir(HARNESS) != adapter_dir(newer)
    assert installed_bin(HARNESS) is not None and installed_bin(newer) is not None


def test_a_missing_npm_and_a_failed_install_are_readable(
    npm: FakeNpm, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_npm(_command: str) -> str:
        raise ExecutableNotFound("npm is not installed or not on PATH")

    monkeypatch.setattr(adapters, "resolve_executable", no_npm)
    with pytest.raises(AcpStartError, match="npm not found"):
        asyncio.run(ensure_adapter(HARNESS))

    monkeypatch.setattr(adapters, "resolve_executable", lambda command: command)
    broken = FakeNpm(returncode=1, stderr="\n".join(f"line {i}" for i in range(9)))
    monkeypatch.setattr(adapters.subprocess, "run", broken)
    with pytest.raises(
        AcpStartError, match=r"install failed: line 4\nline 5\nline 6\nline 7\nline 8"
    ):
        asyncio.run(ensure_adapter(HARNESS))
    assert installed_bin(HARNESS) is None


def test_a_session_spawns_the_installed_bin_not_npx(npm: FakeNpm, tmp_path: Path) -> None:
    config = EngineConfig(cwd=tmp_path, model="", permission_mode="default", harness="claude-code")
    asyncio.run(ensure_adapter(HARNESS))

    command, args = pick_profile("claude").command(config, HARNESS)

    assert command == installed_bin(HARNESS) and args == ()
    assert "npx" not in Path(command).name
    with pytest.raises(AcpStartError, match="not installed yet"):
        pick_profile("generic").command(config, replace(HARNESS, command="codex-acp"))


def test_the_packaged_table_has_no_npx_for_claude_and_codex() -> None:
    table = load_harnesses()
    for harness_id in ("claude-code", "codex"):
        harness = table.get(harness_id)
        assert harness.via == "npm" and harness.package and "npx" not in harness.requires


def test_the_check_installs_a_missing_adapter_then_checks(
    npm: FakeNpm, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = ConnectionCatalog(tmp_path / "connections.toml")
    monkeypatch.setattr(catalog, "missing", lambda *_: [])
    monkeypatch.setattr(catalog, "discover", lambda _connection: None)

    result = asyncio.run(check_harness(catalog, catalog.harness_table().get("claude-code")))

    assert len(npm.calls) == 1 and installed_bin(HARNESS) is not None
    # Past the install the normal check ran: the fake agent does not answer.
    assert (result.ok, result.installed) == (False, True)
    assert result.error is not None and "does not answer" in result.error


def test_the_check_reports_a_failed_install(
    npm: FakeNpm, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    npm.returncode, npm.stderr = 1, "npm ERR! network"
    catalog = ConnectionCatalog(tmp_path / "connections.toml")
    monkeypatch.setattr(catalog, "missing", lambda *_: [])
    harness = catalog.harness_table().get("claude-code")

    result = asyncio.run(check_harness(catalog, harness))

    assert (result.ok, result.installed) == (False, True)
    assert result.error is not None and "could not be installed" in result.error
    assert result.details is not None and "npm ERR! network" in result.details
