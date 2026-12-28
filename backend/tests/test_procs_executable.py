"""``resolve_executable`` and ``spawn_argv``: how a command becomes something to spawn."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from chassis.core import procs
from chassis.core.procs import ExecutableNotFound, resolve_executable


def test_a_command_on_path_resolves_to_its_full_path(tmp_path: Path, monkeypatch) -> None:
    tool = tmp_path / ("agent-tool.exe" if os.name == "nt" else "agent-tool")
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    assert Path(procs.resolve_executable("agent-tool")).samefile(tool)


def test_a_missing_command_is_named_in_the_error(monkeypatch) -> None:
    monkeypatch.setenv("PATH", "")

    with pytest.raises(procs.ExecutableNotFound, match="no-such-agent") as caught:
        procs.resolve_executable("no-such-agent")

    assert isinstance(caught.value, OSError)


def test_a_binary_is_spawned_directly(monkeypatch) -> None:
    monkeypatch.setattr(procs, "WINDOWS", True)

    assert procs.spawn_argv("C:\\bin\\agent.exe", ["--x"]) == ["C:\\bin\\agent.exe", "--x"]


def test_a_batch_file_goes_through_cmd_on_windows(monkeypatch) -> None:
    monkeypatch.setattr(procs, "WINDOWS", True)
    cmd = "C:\\Windows\\system32\\cmd.exe"
    monkeypatch.setattr(procs.shutil, "which", {"cmd.exe": cmd}.get)

    assert procs.spawn_argv("C:\\npm\\agent.CMD", ["--x"]) == [
        cmd,
        "/c",
        "C:\\npm\\agent.CMD",
        "--x",
    ]
    monkeypatch.setattr(procs, "WINDOWS", False)
    assert procs.spawn_argv("/bin/agent.cmd") == ["/bin/agent.cmd"]


def test_the_agent_client_names_a_missing_command(monkeypatch) -> None:
    import asyncio

    from chassis.acp.jsonrpc import JsonRpcClient, StdioAgent

    monkeypatch.setenv("PATH", "")
    client = JsonRpcClient(StdioAgent(command="no-such-agent", args=(), cwd=".", env={}))

    with pytest.raises(procs.ExecutableNotFound, match="no-such-agent"):
        asyncio.run(client.start())


@pytest.mark.parametrize("entry", ["", ".", "bin"])
def test_a_relative_path_entry_never_names_a_program(tmp_path: Path, monkeypatch, entry) -> None:
    """Chassis run inside a cloned repo does not take the repo's own `git`."""
    folder = tmp_path / entry
    folder.mkdir(exist_ok=True)
    fake = folder / ("tool.cmd" if os.name == "nt" else "tool")
    fake.write_text("")
    fake.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", entry)
    with pytest.raises(ExecutableNotFound):
        resolve_executable("tool")


@pytest.mark.skipif(os.name != "nt", reason="the current folder is searched on Windows only")
def test_the_current_folder_is_not_searched_on_windows(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "tool.cmd").write_text("")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ExecutableNotFound):
        resolve_executable("tool")
    assert shutil.which("tool") is None
