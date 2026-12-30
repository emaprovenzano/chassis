"""Codex through ``codex-acp``: its own mode ids for the chassis permission modes."""

from __future__ import annotations

from .generic import GenericProfile

MODE_IDS = {
    "default": "read-only",
    "acceptEdits": "workspace-write",
    "auto": "agent",
}


class CodexProfile(GenericProfile):
    """Codex's modes: Ask is read-only, Accept edits is workspace-write, Automatic is agent."""

    def mode_id(self, mode: str, modes: tuple[str, ...]) -> str | None:
        wanted = MODE_IDS.get(mode)
        return wanted if wanted is not None and wanted in modes else None

    def review_mode_id(self, modes: tuple[str, ...]) -> str | None:
        """codex-acp's Auto review mode, when the agent advertises it."""
        return "agent" if "agent" in modes else None
