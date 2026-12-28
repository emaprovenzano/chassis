"""Claude Code sessions opened outside chassis, exposed as read-only runs."""

from ..runs.registry import EXTERNAL_PREFIX, normalize_parent
from .sessions import ExternalSessions

__all__ = ["EXTERNAL_PREFIX", "ExternalSessions", "normalize_parent"]
