"""The JSON-RPC client: matching, notifications, refused methods, framing, redaction, shutdown."""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import time
from pathlib import Path

import pytest

from chassis.acp.jsonrpc import AcpProtocolError, JsonRpcClient, StdioAgent
from chassis.core.procs import pid_alive

SECRET = "fake-secret-value-0123456789"


def run(coro, timeout: float = 10.0):
    return asyncio.run(asyncio.wait_for(coro, timeout))


def write_script(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8", newline="\n")
    return path


def agent(path: Path, cwd: Path, secrets: tuple[str, ...] = ()) -> StdioAgent:
    return StdioAgent(
        command=sys.executable,
        args=(str(path),),
        cwd=str(cwd),
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
        secrets=secrets,
    )


def test_request_matches_its_response_and_notifications_arrive(tmp_path: Path) -> None:
    script = write_script(
        tmp_path,
        "echo.py",
        """
import json, sys
for raw in sys.stdin:
    message = json.loads(raw)
    if message.get("method") == "note":
        print(json.dumps({"jsonrpc": "2.0", "method": "note", "params": {"seen": 1}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"],
                      "result": {"echo": message.get("params")}}), flush=True)
""",
    )
    notes: list[tuple[str, dict]] = []
    seen = asyncio.Event()

    async def on_notification(method: str, params: dict) -> None:
        notes.append((method, params))
        seen.set()

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path), on_notification=on_notification)
        await client.start()
        try:
            await client.notify("note", {"ask": 1})
            first = await client.request("ping", {"x": 1})
            second = await client.request("ping", {"x": 2})
            await asyncio.wait_for(seen.wait(), 5)
        finally:
            await client.close()
        return first, second

    first, second = run(scenario())
    assert first == {"echo": {"x": 1}}
    assert second == {"echo": {"x": 2}}
    assert notes == [("note", {"seen": 1})]


def test_agent_to_client_requests_are_answered(tmp_path: Path) -> None:
    script = write_script(
        tmp_path,
        "ask.py",
        """
import json, sys
def send(payload):
    sys.stdout.write(json.dumps(payload) + "\\n")
    sys.stdout.flush()
for raw in sys.stdin:
    message = json.loads(raw)
    if message.get("method") != "ping":
        continue
    send({"jsonrpc": "2.0", "id": 1, "method": "custom/echo", "params": {"x": 7}})
    answer = json.loads(sys.stdin.readline())
    send({"jsonrpc": "2.0", "id": 2, "method": "fs/read_text_file",
          "params": {"sessionId": "s", "path": "/x"}})
    fs = json.loads(sys.stdin.readline())
    send({"jsonrpc": "2.0", "id": 3, "method": "elicitation/create",
          "params": {"message": "m", "mode": "form"}})
    elicitation = json.loads(sys.stdin.readline())
    send({"jsonrpc": "2.0", "id": message["id"],
          "result": {"custom": answer, "fs": fs, "elicitation": elicitation}})
""",
    )

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path))
        client.register("custom/echo", lambda _method, params: _echo(params))
        await client.start()
        try:
            return await client.request("ping", {})
        finally:
            await client.close()

    answer = run(scenario())
    assert answer["custom"]["result"] == {"got": {"x": 7}}
    assert answer["fs"]["error"]["code"] == -32601
    assert "does not provide fs/read_text_file" in answer["fs"]["error"]["message"]
    assert answer["elicitation"]["result"] == {"action": "decline"}


async def _echo(params: dict) -> dict:
    return {"got": params}


def test_malformed_frame_fails_the_session(tmp_path: Path) -> None:
    script = write_script(
        tmp_path,
        "bad.py",
        """
import sys
print("this is not json", flush=True)
sys.stdin.read()
""",
    )

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path))
        await client.start()
        try:
            await client.request("ping", {})
        finally:
            await client.close()

    with pytest.raises(AcpProtocolError, match="malformed JSON frame"):
        run(scenario())


def test_a_frame_over_the_limit_fails_and_names_it(tmp_path: Path) -> None:
    script = write_script(
        tmp_path,
        "big.py",
        """
import sys
sys.stdout.write("x" * 4096 + "\\n")
sys.stdout.flush()
sys.stdin.read()
""",
    )

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path), frame_limit=512)
        await client.start()
        try:
            await client.request("ping", {})
        finally:
            await client.close()

    with pytest.raises(AcpProtocolError, match="512 byte limit"):
        run(scenario())


def test_the_stderr_tail_is_bounded_and_redacted(tmp_path: Path) -> None:
    script = write_script(
        tmp_path,
        "crash.py",
        f"""
import sys, time
sys.stderr.write("failed with {SECRET}\\n")
sys.stderr.flush()
time.sleep(0.3)
print("not json either", flush=True)
sys.stdin.read()
""",
    )

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path, secrets=(SECRET,)))
        await client.start()
        try:
            await client.request("ping", {})
        finally:
            await client.close()

    with pytest.raises(AcpProtocolError) as error:
        run(scenario())
    message = str(error.value)
    assert "malformed JSON frame" in message
    assert "stderr tail" in message
    assert SECRET not in message
    assert "***" in message


def test_close_stops_the_whole_process_group(tmp_path: Path) -> None:
    child_file = tmp_path / "child.pid"
    script = write_script(
        tmp_path,
        "parent.py",
        f"""
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
open({str(child_file)!r}, "w").write(str(child.pid))
time.sleep(60)
""",
    )

    async def scenario():
        client = JsonRpcClient(agent(script, tmp_path))
        await client.start()
        await asyncio.sleep(0.3)
        child_pid = int(child_file.read_text(encoding="utf-8"))
        await client.close()
        return child_pid

    child_pid = run(scenario())
    deadline = time.monotonic() + 5
    alive = True
    while time.monotonic() < deadline:
        if not pid_alive(child_pid):
            alive = False
            break
        time.sleep(0.05)
    if alive:  # never leave a stray process behind, even when the assertion fails
        os.kill(child_pid, signal.SIGTERM)
    assert alive is False
