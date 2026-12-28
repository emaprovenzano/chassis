"""Deterministic ``chassis init`` / ``deinit``: no AI, no network, never overwrites.

Every step is computed by one function that either plans or applies it, so the plan shown to
the user is exactly what runs. Files that already exist only get a marked block or a merged
key; anything the user changed by hand is listed and left alone.
"""

from __future__ import annotations

from ..core.pathutil import claude_absolute
from .agents import (
    MCP_JSON_SERVER,
    OPENCODE_SERVER,
    claude_deny_rules,
    opencode_deny_pattern,
)
from .apply import init_project, plan_init
from .deinit import deinit_project
from .meta import write_identity
from .plan import (
    BROAD_LIMIT,
    DEFAULT_SYSTEM_DIRS,
    InitPlan,
    InitRefused,
    NotARepo,
    Step,
    refusal,
)

__all__ = [
    "BROAD_LIMIT",
    "DEFAULT_SYSTEM_DIRS",
    "MCP_JSON_SERVER",
    "OPENCODE_SERVER",
    "InitPlan",
    "InitRefused",
    "NotARepo",
    "Step",
    "claude_absolute",
    "claude_deny_rules",
    "deinit_project",
    "init_project",
    "opencode_deny_pattern",
    "plan_init",
    "refusal",
    "write_identity",
]
