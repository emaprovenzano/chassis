"""Tiny frontmatter and fact-tag parsers for memory files (no YAML dependency)."""

from __future__ import annotations

import re
from typing import Any

DATE = r"\d{4}-\d{2}-\d{2}"
TAG_RE = re.compile(rf"\[(?P<stated>stated)\]|\[accepted (?P<acc>{DATE})\]|\(log:(?P<log>{DATE})\)")


def _scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _value(raw: str) -> str | list[str]:
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [_scalar(item) for item in raw[1:-1].split(",") if item.strip()]
    return _scalar(raw)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, int]:
    """Return ``(frontmatter, body, body_start_line)``; line numbers are 1-based."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 1
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            meta: dict[str, Any] = {}
            for line in lines[1:index]:
                key, sep, raw = line.partition(":")
                if sep and key.strip() and not line.startswith((" ", "\t")):
                    meta[key.strip()] = _value(raw)
            return meta, "\n".join(lines[index + 1 :]), index + 2
    return {}, text, 1


def parse_facts(body: str, first_line: int) -> list[dict[str, Any]]:
    """Facts are body lines starting with ``- ``; ``line`` is the line number in the file."""
    facts = []
    for offset, line in enumerate(body.splitlines()):
        if not line.startswith("- "):
            continue
        tags: list[dict[str, str]] = []
        for match in TAG_RE.finditer(line):
            if match.group("stated"):
                tags.append({"kind": "stated"})
            elif match.group("acc"):
                tags.append({"kind": "accepted", "date": match.group("acc")})
            else:
                tags.append({"kind": "log", "date": match.group("log")})
        facts.append({"line": first_line + offset, "text": line[2:].strip(), "tags": tags})
    return facts
