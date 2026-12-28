"""Fixtures for the ACP tests: the fake agent, the pinned schema and the HTTP helpers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parents[1]
FAKE_AGENT = TESTS_DIR / "fixtures" / "acp" / "fake_agent.py"
SCHEMA_PATH = TESTS_DIR / "fixtures" / "acp" / "v1" / "schema.json"

# The HTTP helpers of the sessions tests, and the schema validator.
sys.path.insert(0, str(TESTS_DIR / "sessions"))
sys.path.insert(0, str(TESTS_DIR / "runs"))
from test_acp_schema import validator  # noqa: E402


@pytest.fixture(scope="session")
def acp_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schema_validator(acp_schema: dict):
    """``validator("SessionUpdate")`` — the pinned schema, wrapped."""
    return lambda name: validator(acp_schema, name)


@pytest.fixture()
def fake_agent() -> Path:
    return FAKE_AGENT
