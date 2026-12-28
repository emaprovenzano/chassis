"""Unit tests for credential redaction."""

from __future__ import annotations

import time

import pytest

from chassis.runs.redact import redact, redact_value


def test_sk_key_is_masked() -> None:
    text = "auth ANTHROPIC key sk-abcdefghijklmnopqrstuvwxyz end"
    assert redact(text) == "auth ANTHROPIC key *** end"


def test_short_sk_prefix_is_untouched() -> None:
    assert redact("sk-short") == "sk-short"


def test_assigned_secrets_are_masked_case_insensitively() -> None:
    text = "TOKEN=abc123\nAPI_KEY: xyz\nSecret = hunter2\npassword:letmein"
    assert redact(text) == "TOKEN=***\nAPI_KEY:***\nSecret=***\npassword:***"


def test_word_containing_token_is_not_masked() -> None:
    assert redact('"output_tokens": 42') == '"output_tokens": 42'


def test_redact_value_walks_nested_structures() -> None:
    value = {
        "command": "curl -H 'Authorization: TOKEN=abc123'",
        "args": ["sk-abcdefghijklmnopqrstuvwx", 3],
        "nested": {"password": "p", "plain": "ok"},
    }

    redacted = redact_value(value)

    assert redacted["command"] == "curl -H 'Authorization: TOKEN=***"
    assert redacted["args"] == ["***", 3]
    assert redacted["nested"] == {"password": "***", "plain": "ok"}


def test_redact_event_masks_every_acp_payload() -> None:
    from chassis.runs.registry import _redact_event
    from chassis.runs.schemas import ChassisEvent

    secret = "sk-abcdefghijklmnopqrstuvwx"
    event = ChassisEvent(
        seq=0,
        type="update",
        update={
            "sessionUpdate": "tool_call",
            "toolCallId": "t1",
            "title": f"Run: curl {secret}",
            "rawInput": {"command": "TOKEN=abc123"},
            "content": [
                {
                    "type": "diff",
                    "path": "/w/x.py",
                    "oldText": "password: hunter2",
                    "newText": f"key {secret}",
                }
            ],
        },
    )

    redacted = _redact_event(event)

    assert secret not in redacted.update["title"]
    assert redacted.update["rawInput"]["command"] == "TOKEN=***"
    assert redacted.update["content"][0]["oldText"] == "password:***"
    assert secret not in redacted.update["content"][0]["newText"]


def test_redact_event_masks_turn_text_and_notice_titles() -> None:
    from chassis.runs.registry import _redact_event
    from chassis.runs.schemas import ChassisEvent

    secret = "sk-abcdefghijklmnopqrstuvwx"
    turn = ChassisEvent(
        seq=1,
        type="turn_end",
        turn={"stopReason": "end_turn", "is_error": False, "text": f"done {secret}"},
    )
    notice = ChassisEvent(
        seq=2,
        type="update",
        update={
            "sessionUpdate": "notice",
            "severity": "warning",
            "title": "denied",
            "description": f"the tool tried {secret}",
        },
    )

    assert secret not in _redact_event(turn).turn["text"]
    assert secret not in _redact_event(notice).update["description"]


@pytest.mark.parametrize(
    "text",
    [
        "curl --password hunter2",
        "mysql --token hunter2 x",
        "Authorization: Bearer hunter2",
        'curl -H "Authorization: Bearer hunter2" u',
        "GITHUB_TOKEN=hunter2 gh",
        "token=hunter2",
        "api_key: hunter2",
        "AWS_SECRET=hunter2",
        "--api-key=hunter2",
    ],
)
def test_every_secret_shape_is_masked(text: str) -> None:
    assert "hunter2" not in redact(text)


@pytest.mark.parametrize(
    "text",
    [
        "the token count is 5",
        "git log --token",
        "author: me",
        "max_tokens=5",
        "mytoken=abc",
        "grep -rn token src",
        "x --secret --other",
    ],
)
def test_harmless_text_mentioning_a_word_stays_unchanged(text: str) -> None:
    assert redact(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("GITHUB_TOKEN=abc", "GITHUB_TOKEN=***"),
        ("x-api-key: abc", "x-api-key:***"),
        ("--db-password=zz", "--db-password=***"),
        ("_token=abc", "_token=***"),
    ],
)
def test_the_least_secret_pattern_masks_without_eating_the_prefix(text: str, expected: str) -> None:
    assert redact(text) == expected


def test_redaction_of_a_long_dashed_string_is_linear() -> None:
    text = "a-" * 16000
    started = time.monotonic()

    assert redact(text) == text
    assert time.monotonic() - started < 1.0
