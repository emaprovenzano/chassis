"""Harness profiles: the quirks of Claude Code, OpenCode, Codex and Antigravity.

One small object per harness.
"""

from __future__ import annotations

from .antigravity import AntigravityProfile
from .base import HarnessProfile
from .claude import ClaudeProfile
from .codex import CodexProfile
from .generic import GenericProfile
from .opencode import OpenCodeProfile

PROFILES: dict[str, type[HarnessProfile]] = {
    "claude": ClaudeProfile,
    "opencode": OpenCodeProfile,
    "antigravity": AntigravityProfile,
    "codex": CodexProfile,
}


def pick_profile(name: str | None) -> HarnessProfile:
    """The profile a harness row names (``claude``, ``opencode``); anything else is generic."""
    return PROFILES.get(name or "", GenericProfile)()


__all__ = ["HarnessProfile", "pick_profile"]
