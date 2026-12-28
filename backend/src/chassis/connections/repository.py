"""Edit one ``[connections.<id>]`` table of ``connections.toml`` without touching the others.

The file is the user's: comments, ordering and every other table survive. The approach is the
same as ``appearance.py`` for ``chassis.toml`` — keep the untouched lines and replace the one block
whose header matches — plus a ``tomllib`` round-trip before writing, so chassis never persists a
file it cannot read back.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any

from ..core import logs

CONNECTION_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
HEADER = re.compile(
    r"^\s*\[\s*connections\s*\.\s*(?P<key>\"[^\"]+\"|'[^']+'|[A-Za-z0-9._-]+)\s*\]\s*$"
)
ANY_HEADER = re.compile(r"^\s*\[")
#: Keys written back, in this order; anything else in the table is dropped, which is why the
#: caller always passes the merged table and not a partial one.
ORDER = (
    "label",
    "harness",
    "executable",
    "args",
    "config_dir",
    "endpoint",
    "models",
    "default_model",
    "default_effort",
    "secret",
    "enabled",
    "efforts",
    "env",
    "secrets",
    "config_options",
    "context_windows",
)


#: Keys replaced as a whole on every write: a connection has one key source, never a mix.
REPLACED = frozenset({"secret"})


class ConnectionFileError(ValueError):
    """The connection table could not be written."""


def check_id(connection_id: str) -> str:
    if not CONNECTION_ID.fullmatch(connection_id):
        raise ConnectionFileError(f"invalid connection id: {connection_id!r}")
    return connection_id


def read_table(path: Path, connection_id: str) -> dict[str, Any]:
    """The table as it is on disk, or ``{}``."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    table = data.get("connections")
    if not isinstance(table, dict):
        return {}
    values = table.get(connection_id)
    return values if isinstance(values, dict) else {}


def write_connection(path: Path, connection_id: str, values: dict[str, Any]) -> dict[str, Any]:
    """Merge *values* into the connection's table, rewrite that block, return the merged table."""
    check_id(connection_id)
    path = Path(path)
    existing = read_table(path, connection_id)
    merged = _merge(existing, {k: v for k, v in values.items() if v is not None})
    text = _read_text(path)
    kept = _without_block(text, connection_id)
    block = _block(connection_id, merged)
    body = _join(kept, block)
    _validate(body)
    _atomic_write(path, body)
    logs.event(
        "connections",
        "connectionsfile.write",
        level=logs.AI_SUPP,
        table=connection_id,
        keys=",".join(sorted(merged)),
    )
    return merged
    _atomic_write(Path(path), body)


def set_enabled(path: Path, connection_id: str, enabled: bool) -> dict[str, Any]:
    """Flip ``enabled`` on an existing table; nothing else changes."""
    values = dict(read_table(path, connection_id))
    values["enabled"] = enabled
    return write_connection(path, connection_id, values)


def _merge(existing: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    for key, value in values.items():
        if key in REPLACED:
            merged[key] = value
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def _block(connection_id: str, values: dict[str, Any]) -> str:
    lines = [f"[connections.{_key(connection_id)}]"]
    for name in ORDER:
        if name not in values:
            continue
        rendered = _value(values[name])
        if rendered is None:
            continue
        lines.append(f"{_key(name)} = {rendered}")
    for name, value in values.items():
        if name in ORDER:
            continue
        rendered = _value(value)
        if rendered is not None:
            lines.append(f"{_key(name)} = {rendered}")
    return "\n".join(lines)


def _without_block(text: str, connection_id: str) -> list[str]:
    kept: list[str] = []
    skipping = False
    for line in text.splitlines():
        match = HEADER.match(line)
        if match is not None:
            found = _header_id(match)
            # A table of its own, and its subtables (`[connections.x.secret]`, `.env`):
            # the rewritten block carries them inside the table, so they must not stay behind.
            skipping = found == connection_id or found.startswith(f"{connection_id}.")
            if skipping:
                continue
        elif ANY_HEADER.match(line):
            skipping = False
        if not skipping:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def _header_id(match: re.Match[str]) -> str:
    return match.group("key").strip().strip("\"'")


def _join(kept: list[str], block: str) -> str:
    body = "\n".join(kept)
    return (body + "\n\n" if body else "") + block + "\n"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _validate(body: str) -> None:
    try:
        tomllib.loads(body)
    except tomllib.TOMLDecodeError as exc:  # pragma: no cover - written by this module
        raise ConnectionFileError(
            f"refusing to write an unreadable connections.toml: {exc}"
        ) from exc


def _atomic_write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else json.dumps(name)


def _value(value: Any) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (list, tuple)):
        items = [_value(item) for item in value]
        return "[" + ", ".join(item for item in items if item is not None) + "]"
    if isinstance(value, dict):
        pairs = []
        for key, item in value.items():
            rendered = _value(item)
            if rendered is not None:
                pairs.append(f"{_key(str(key))} = {rendered}")
        return "{" + ", ".join(pairs) + "}"
    return None
