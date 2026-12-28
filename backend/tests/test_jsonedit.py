"""Textual JSON edits keep everything else byte for byte."""

from __future__ import annotations

import json

import pytest

from chassis.core import jsonedit as je

SERVER = {"type": "stdio", "command": "chassis", "args": ["mem", "mcp"]}
PATH = ["mcpServers", "chassis-mem"]

DOCS = [
    '{"a":1}',
    '{\n  "a": 1,\n  "mcpServers": {\n    "x": {"c": 1}\n  }\n}\n',
    "{}",
    "{\n}\n",
    '{"mcpServers":{}}',
    '{\n    "a": [1, 2],\n    "mcpServers": {\n        "x": 1,\n        "y": {"z": 2}\n    }\n}',
]


@pytest.mark.parametrize("text", DOCS)
def test_insert_then_remove_restores_the_document(text: str) -> None:
    added = je.set_member(text, PATH, SERVER)
    assert json.loads(added)["mcpServers"]["chassis-mem"] == SERVER
    removed = je.remove_member(added, PATH)
    expected = json.loads(text)
    expected.setdefault("mcpServers", {})
    assert json.loads(removed) == expected


@pytest.mark.parametrize("text", DOCS[1:2] + DOCS[5:])
def test_existing_content_stays_byte_for_byte(text: str) -> None:
    added = je.set_member(text, PATH, SERVER)
    first = text.index('"x"')
    assert added[: first + 3] == text[: first + 3]
    assert je.remove_member(added, PATH) == text


def test_existing_key_is_not_replaced() -> None:
    text = '{"mcpServers": {"chassis-mem": {"command": "mine"}}}'
    assert je.set_member(text, PATH, SERVER) == text


def test_arrays_append_dedupe_and_remove() -> None:
    text = '{\n  "instructions": [\n    "a.md"\n  ]\n}\n'
    added = je.append_element(text, ["instructions"], "m/MEMORY.md")
    assert json.loads(added)["instructions"] == ["a.md", "m/MEMORY.md"]
    assert je.append_element(added, ["instructions"], "m/MEMORY.md") == added
    assert je.remove_element(added, ["instructions"], "m/MEMORY.md") == text
    only = je.append_element("{}", ["instructions"], "m/MEMORY.md")
    assert json.loads(only) == {"instructions": ["m/MEMORY.md"]}
    assert json.loads(je.remove_element(only, ["instructions"], "m/MEMORY.md")) == {}


def test_comments_and_non_objects_are_refused() -> None:
    for bad in ('{\n // c\n "a": 1}', "[1]", "not json", ""):
        with pytest.raises(je.JsonEditError):
            je.set_member(bad, PATH, SERVER)


def test_is_empty_document() -> None:
    assert je.is_empty_document("{}")
    assert je.is_empty_document('{"$schema": "x"}', ("$schema",))
    assert not je.is_empty_document('{"a": 1}')
