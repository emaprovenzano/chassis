"""Edit a JSON document as text so that everything chassis does not own stays byte for byte.

Only plain JSON is supported: a file with comments or trailing commas raises
:class:`JsonEditError` and the caller leaves it alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

_DECODER = json.JSONDecoder()
INDENT = "  "


class JsonEditError(ValueError):
    """The text is not a plain JSON object."""


@dataclass(frozen=True)
class _Item:
    key: str | None
    start: int  # first character of the key (members) or of the value (elements)
    vstart: int
    vend: int


def _ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _items(text: str, open_at: int) -> tuple[list[_Item], int]:
    """Members of the object (or elements of the array) opened at *open_at*, and its close index."""
    is_object = text[open_at] == "{"
    close = "}" if is_object else "]"
    items: list[_Item] = []
    i = _ws(text, open_at + 1)
    while text[i] != close:
        start = i
        key = None
        if is_object:
            key, i = _DECODER.raw_decode(text, i)
            i = _ws(text, i) + 1  # the colon
            i = _ws(text, i)
        vstart = i
        _, i = _DECODER.raw_decode(text, i)
        items.append(_Item(key, start, vstart, i))
        i = _ws(text, i)
        if text[i] == ",":
            i = _ws(text, i + 1)
    return items, i


def _check(text: str) -> None:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise JsonEditError(str(exc)) from None
    if not isinstance(data, dict):
        raise JsonEditError("top level is not an object")


def _open_at(text: str) -> int:
    return _ws(text, 1 if text.startswith("﻿") else 0)


def _container(text: str, path: list[str]) -> tuple[int, str] | None:
    """Index of the ``{`` or ``[`` reached by *path*, or None when a key is missing."""
    at = _open_at(text)
    for key in path:
        if text[at] != "{":
            return None
        members, _ = _items(text, at)
        found = next((m for m in members if m.key == key), None)
        if found is None:
            return None
        at = found.vstart
    return at, text[at]


def get(text: str, path: list[str]) -> Any:
    """The value at *path*, or None."""
    _check(text)
    data: Any = json.loads(text)
    for key in path:
        if not isinstance(data, dict) or key not in data:
            return None
        data = data[key]
    return data


def _indent_of(text: str, index: int) -> str:
    line_start = text.rfind("\n", 0, index) + 1
    prefix = text[line_start:index]
    return prefix if not prefix.strip() else ""


def _render(value: Any, indent: str, inline: bool) -> str:
    if inline:
        return json.dumps(value)
    return json.dumps(value, indent=2).replace("\n", "\n" + indent)


def _insert(text: str, at: int, rendered_for: Any, key: str | None) -> str:
    """Add a member (*key* given) or element to the container opened at *at*."""
    items, close = _items(text, at)
    inline = "\n" not in text[at:close]
    if items:
        indent = _indent_of(text, items[-1].start) if not inline else ""
        last = items[-1].vend
    else:
        indent = ""
        last = at + 1
    if not items and not inline:
        base = _indent_of(text, at) or _indent_of(text, text.rfind("\n", 0, at) + 1)
        indent = base + INDENT
    body = _render(rendered_for, indent, inline)
    entry = f"{json.dumps(key)}: {body}" if key is not None else body
    if items:
        glue = ", " if inline else ",\n" + indent
        return text[:last] + glue + entry + text[last:]
    if inline:
        return text[: at + 1] + entry + text[close:]
    closing = _indent_of(text, close)
    return text[: at + 1] + "\n" + indent + entry + "\n" + closing + text[close:]


def set_member(text: str, path: list[str], value: Any) -> str:
    """Add ``path[-1]: value`` unless that key exists; missing parent objects are created."""
    _check(text)
    for depth in range(len(path)):
        parent = _container(text, path[:depth])
        assert parent is not None
        if _container(text, path[: depth + 1]) is not None:
            continue
        leaf = path[depth] if depth == len(path) - 1 else None
        if leaf is not None:
            return _insert(text, parent[0], value, leaf)
        text = _insert(text, parent[0], {}, path[depth])
    return text


def append_element(text: str, path: list[str], value: Any) -> str:
    """Append *value* to the array at *path* (created when missing) unless already there."""
    _check(text)
    found = get(text, path)
    if found is None:
        return set_member(text, path, [value])
    if not isinstance(found, list):
        raise JsonEditError(f"{'.'.join(path)} is not an array")
    if value in found:
        return text
    container = _container(text, path)
    assert container is not None
    return _insert(text, container[0], value, None)


def remove_member(text: str, path: list[str]) -> str:
    """Remove the member at *path*; nothing happens when it is missing."""
    _check(text)
    parent = _container(text, path[:-1])
    if parent is None or parent[1] != "{":
        return text
    members, close = _items(text, parent[0])
    index = next((n for n, m in enumerate(members) if m.key == path[-1]), None)
    if index is None:
        return text
    return _cut(text, parent[0], members, index, close)


def remove_element(text: str, path: list[str], value: Any) -> str:
    """Remove *value* from the array at *path*, and the array when it becomes empty."""
    _check(text)
    found = get(text, path)
    container = _container(text, path)
    if not isinstance(found, list) or container is None or value not in found:
        return text
    if found == [value]:
        return remove_member(text, path)
    items, close = _items(text, container[0])
    index = next(n for n, item in enumerate(found) if item == value)
    return _cut(text, container[0], items, index, close)


def _cut(text: str, open_at: int, items: list[_Item], index: int, close: int) -> str:
    item = items[index]
    if len(items) == 1:
        return text[: open_at + 1] + text[close:]
    if index > 0:
        return text[: items[index - 1].vend] + text[item.vend :]
    return text[: item.start] + text[items[1].start :]


def is_empty_document(text: str, ignore: tuple[str, ...] = ()) -> bool:
    """True when the object has no members besides *ignore*."""
    data = json.loads(text)
    return isinstance(data, dict) and not (set(data) - set(ignore))
