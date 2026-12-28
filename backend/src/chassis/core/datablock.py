"""Text that is data inside a prompt: it cannot open or close the block that holds it."""

from __future__ import annotations

import re


def defuse(text: str, tag: str) -> str:
    """*text* with every opening or closing *tag* broken, whatever its case or spacing."""
    return re.sub(rf"<(\s*/?\s*{re.escape(tag)})", r"<\\\1", text, flags=re.IGNORECASE)
