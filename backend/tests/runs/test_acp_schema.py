"""Every ACP payload the translator emits is valid against the pinned ACP v1 schema.

The schema file is `tests/fixtures/acp/v1/schema.json`: commit d971c3ae0fbf of
agentclientprotocol/agent-client-protocol, sha256 recorded in the README next to it. The chassis
envelope is ours; only the ACP parts inside it are validated here.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from chassis.runs.translate_claude import translate_line

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SCHEMA_PATH = FIXTURES / "acp" / "v1" / "schema.json"
LOG = FIXTURES / "claude" / "every_line.jsonl"
SCHEMA_SHA256 = "9da900d14f5a6764b97be01b28940c3e90e2b2574a4bf8f3a87ec9cd0d08a547"


def events() -> list:
    translated = []
    for seq, line in enumerate(LOG.read_text(encoding="utf-8").splitlines(keepends=True)):
        translated.extend(translate_line(seq, line))
    return translated


@pytest.fixture(scope="module")
def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validator(schema: dict, name: str) -> Draft202012Validator:
    # A sub-schema must be wrapped with the document's $defs, or its internal $refs do not resolve.
    root = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{name}"}
    return Draft202012Validator(root)


def test_the_pinned_schema_is_the_expected_file() -> None:
    digest = hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
    assert digest == SCHEMA_SHA256


def test_updates_match_the_session_update_union(schema: dict) -> None:
    check = validator(schema, "SessionUpdate")
    updates = [event.update for event in events() if event.type == "update"]
    assert updates
    for update in updates:
        assert update is not None
        check.validate(update)


def test_permission_tool_calls_match_tool_call_update(schema: dict) -> None:
    check = validator(schema, "ToolCallUpdate")
    calls = [
        event.permission["toolCall"]
        for event in events()
        if event.type == "permission_request" and event.permission
    ]
    assert calls
    for call in calls:
        check.validate(call)


def test_permission_options_match_the_schema(schema: dict) -> None:
    check = validator(schema, "PermissionOption")
    options = [
        option
        for event in events()
        if event.type == "permission_request" and event.permission
        for option in event.permission["options"]
    ]
    assert len(options) == 3
    for option in options:
        check.validate(option)


def test_permission_outcomes_match_the_schema(schema: dict) -> None:
    check = validator(schema, "RequestPermissionOutcome")
    outcomes = [
        event.permission["outcome"]
        for event in events()
        if event.type == "permission_resolved" and event.permission
    ]
    assert outcomes
    for outcome in outcomes:
        check.validate(outcome)


def test_turn_stop_reasons_match_the_schema(schema: dict) -> None:
    check = validator(schema, "StopReason")
    stop_reasons = [event.turn["stopReason"] for event in events() if event.type == "turn_end"]
    assert stop_reasons
    for stop_reason in stop_reasons:
        check.validate(stop_reason)
