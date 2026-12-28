"""Reading, merging and writing TOML files.

Two ways to write: ``update``/``write`` re-serialise the whole file (the app's ``config.toml``,
which chassis owns); ``replace_tables`` swaps whole tables as text and keeps every other line
(the user's ``connections.toml``, the project's ``chassis.toml``).
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from . import safefs

ANY_HEADER = re.compile(r"^\s*\[")


def replace_tables(text: str, headers: list[re.Pattern[str]], blocks: list[str]) -> str:
    """Drop every table whose header matches one of *headers*; append *blocks* at the end."""
    kept: list[str] = []
    skipping = False
    for line in text.splitlines():
        if any(header.match(line) for header in headers):
            skipping = True
        elif ANY_HEADER.match(line):
            skipping = False
        if not skipping:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    body = "\n".join(kept) + ("\n\n" if kept and blocks else "") + "\n\n".join(blocks)
    return body.rstrip("\n") + "\n" if body.strip() else ""


def write_checked(base: Path, path: Path, body: str) -> None:
    """Write *body* atomically under *base*, and never a file that cannot be read back as TOML."""
    tomllib.loads(body)
    safefs.write_text(base, path, body)


def quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


# --- whole-file access ---

BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(name: str) -> str:
    return name if BARE_KEY.fullmatch(name) else json.dumps(name)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    return json.dumps(str(value))


def dumps(data: dict[str, Any], prefix: str = "") -> str:
    """Serialize nested dicts of scalars and lists as TOML tables."""
    scalars = {k: v for k, v in data.items() if not isinstance(v, dict)}
    tables = {k: v for k, v in data.items() if isinstance(v, dict)}
    out = ""
    if scalars and prefix:
        out += f"[{prefix}]\n"
    out += "".join(f"{_key(k)} = {_value(v)}\n" for k, v in scalars.items())
    for name, table in tables.items():
        path = f"{prefix}.{_key(name)}" if prefix else _key(name)
        out += ("\n" if out else "") + dumps(table, path)
    return out


def read(path: Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_repo(base: Path, path: Path) -> dict[str, Any] | None:
    """A TOML file that came with a project, or ``None`` when it is missing, broken or hostile."""
    try:
        return tomllib.loads(safefs.read_text(base, path))
    except (OSError, ValueError, RecursionError):
        return None


def merge(into: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            merge(into[key], value)
        else:
            into[key] = value
    return into


def write(base: Path, path: Path, data: dict[str, Any]) -> None:
    """Replace the whole file with *data*, atomically."""
    write_checked(base, path, dumps(data))


def update(base: Path, path: Path, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge *patch* into the file and write it back atomically."""
    data = merge(read(path), patch)
    write(base, path, data)
    return data
