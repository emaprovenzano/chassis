"""Default prompts shipped in the package."""

from __future__ import annotations

from importlib import resources


def load(name: str) -> str:
    """The text of prompt *name*, with its front matter."""
    return (resources.files("chassis") / "prompts" / f"{name}.md").read_text(encoding="utf-8")
