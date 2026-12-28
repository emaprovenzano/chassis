"""Claude Code's own model list: the initialize exchange behind ``/model``.

The recorded reply in ``fixtures/claude/initialize_models.json`` was taken from a real
``claude -p`` in a scratch container (Claude Code 2.1.329, default account): its
``control_response.response`` with the fields this code reads, the commands and agents dropped.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from chassis.engines.profiles import claude as claude_module
from chassis.engines.profiles.base import ModelListing
from chassis.engines.profiles.claude import (
    ClaudeProfile,
    claude_models,
    parse_claude_models,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "claude" / "initialize_models.json"

#: A stand-in for ``claude``: the answer comes from the fixture, and what it received is kept.
FAKE_CLAUDE = """
import json
import os
import sys

request = json.loads(sys.stdin.readline())
assert request["type"] == "control_request", request
assert request["request"] == {"subtype": "initialize", "hooks": None}, request
path = os.environ["FAKE_CLAUDE_ARGV"]
with open(path, "w", encoding="utf-8") as handle:
    json.dump({"argv": sys.argv[1:], "cwd": os.getcwd()}, handle)
with open(os.environ["FAKE_CLAUDE_REPLY"], encoding="utf-8") as handle:
    reply = json.load(handle)
sys.stdout.write(json.dumps(reply) + "\\n")
sys.stdout.flush()
"""

#: A stand-in for ``claude`` that never answers.
SILENT_CLAUDE = """
import sys
import time

sys.stdin.readline()
time.sleep(30)
"""


def recorded() -> dict[str, Any]:
    reply = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return reply["response"]["response"]


def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str) -> tuple[Path, Path]:
    """A script in place of ``claude``; returns it and the file that keeps what it received."""
    script = tmp_path / "fake_claude.py"
    script.write_text(source, encoding="utf-8")
    argv_file = tmp_path / "received.json"
    monkeypatch.setattr(
        claude_module,
        "spawn_argv",
        lambda executable, args=(): [sys.executable, str(script), *args],
    )
    return script, argv_file


def test_the_recorded_reply_is_claudes_fourteen_models() -> None:
    models = parse_claude_models(recorded())

    assert [model.id for model in models] == [
        "default",
        "opus",
        "sonnet",
        "fable",
        "haiku",
        "claude-fable-5-1",
        "claude-haiku-4-5-20251001",
        "claude-sonnet-5",
        "claude-opus-5",
        "claude-fable-5",
        "claude-opus-4-8",
        "claude-opus-4-7",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
    ]
    by_id = {model.id: model for model in models}
    assert by_id["default"].label == "Default (recommended)"
    assert by_id["opus"].label == "Opus 5.5"
    assert by_id["claude-fable-5-1"].label == "Fable 5.1"
    assert by_id["claude-haiku-4-5-20251001"].label == "Haiku 4.5"
    assert by_id["opus"].efforts == ("low", "medium", "high", "xhigh", "max", "default")
    assert by_id["claude-opus-4-6"].efforts == ("low", "medium", "high", "max", "default")
    assert by_id["claude-haiku-4-5-20251001"].efforts == ()  # it offers no effort
    # This CLI version says no context window; the answer is read when it does (next test).
    assert all(model.context_window is None for model in models)


def test_a_bad_id_is_skipped_and_a_duplicate_keeps_its_first_place() -> None:
    reply = {
        "models": [
            {
                "value": "opus",
                "displayName": "Opus 5.5",
                "supportsEffort": True,
                "supportedEffortLevels": ["low", "high", "low"],
                "contextWindow": 400_000,
            },
            {"value": "opus", "displayName": "Opus again"},
            {"value": "", "displayName": "No id"},
            {"value": "   ", "displayName": "Spaces only"},
            {"value": 42, "displayName": "Not a string"},
            {"value": "bad\u0001id", "displayName": "A control character"},
            {"value": "x" * 201, "displayName": "Too long"},
            "not an object",
            {
                "value": "claude-opus-4-8",
                "displayName": "",
                "supportsEffort": False,
                "supportedEffortLevels": ["low"],
                "contextWindow": 0,
            },
        ]
    }

    models = parse_claude_models(reply)

    assert [model.id for model in models] == ["opus", "claude-opus-4-8"]
    assert models[0].label == "Opus 5.5" and models[0].context_window == 400_000
    assert models[0].efforts == ("low", "high", "default")
    assert models[1].label == "claude-opus-4-8"  # no display name: the id
    assert models[1].efforts == () and models[1].context_window is None


def test_the_exchange_writes_one_initialize_request_in_a_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script, argv_file = fake_claude(tmp_path, monkeypatch, FAKE_CLAUDE)

    listing = claude_models(
        "claude",
        {
            "FAKE_CLAUDE_REPLY": str(FIXTURE),
            "FAKE_CLAUDE_ARGV": str(argv_file),
        },
    )

    assert [model.id for model in listing.models][:5] == [
        "default",
        "opus",
        "sonnet",
        "fable",
        "haiku",
    ]
    received = json.loads(argv_file.read_text(encoding="utf-8"))
    assert received["argv"] == [
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--settings",
        '{"disableAllHooks":true}',
    ]
    assert Path(received["cwd"]).name.startswith("chassis-claude-")
    assert script != Path(received["cwd"])


def test_a_claude_that_never_answers_is_killed_and_gives_no_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, argv_file = fake_claude(tmp_path, monkeypatch, SILENT_CLAUDE)
    monkeypatch.setattr(claude_module, "INITIALIZE_TIMEOUT_S", 0.3)

    started = time.monotonic()
    listing = claude_models("claude", {"FAKE_CLAUDE_ARGV": str(argv_file)})

    assert listing == ModelListing()
    assert time.monotonic() - started < 10  # the timer, not the child's own 30 s


def test_a_claude_that_says_nothing_gives_no_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        claude_module,
        "spawn_argv",
        lambda executable, args=(): [sys.executable, "-c", "pass"],
    )

    assert claude_models("claude", {}) == ModelListing()


def test_an_endpoint_connection_does_not_ask_claudes_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A connection to another server lists its own models: no extra process per refresh."""
    called: list[str] = []

    def fake(executable: str, env: dict[str, str]) -> ModelListing:
        called.append(executable)
        return ModelListing()

    monkeypatch.setattr(claude_module, "claude_models", fake)
    env = {"ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic"}

    assert ClaudeProfile().list_models("claude", env) == ModelListing()
    assert called == []
