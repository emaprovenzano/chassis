"""Harness profiles: the quirks of Claude Code, OpenCode and Antigravity, one small object each."""

from __future__ import annotations

from .antigravity import AntigravityProfile
from .base import HarnessProfile
from .claude import ClaudeProfile
from .generic import GenericProfile
from .opencode import OpenCodeProfile

PROFILES: dict[str, type[HarnessProfile]] = {
    "claude": ClaudeProfile,
    "opencode": OpenCodeProfile,
    "antigravity": AntigravityProfile,
}


def pick_profile(name: str | None) -> HarnessProfile:
    """The profile a harness row names (``claude``, ``opencode``); anything else is generic."""
    return PROFILES.get(name or "", GenericProfile)()


__all__ = ["HarnessProfile", "pick_profile"]
