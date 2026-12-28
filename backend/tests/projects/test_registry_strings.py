"""The registry stores any name and path it is given, and never a second entry."""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.projects.repository import ProjectRegistry


def test_a_name_and_a_folder_with_an_emoji_are_stored_and_read_back(tmp_path: Path) -> None:
    folder = tmp_path / "demo-😀"
    folder.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    path = tmp_path / "projects.toml"

    registry = ProjectRegistry(path)
    registry.add(folder)
    registry.add(other)  # a second save writes every entry again

    entries = {entry.path: entry for entry in ProjectRegistry(path).list()}
    assert entries[folder.resolve()].name == "demo-😀"
    assert len(entries) == 2


def test_a_del_character_round_trips(tmp_path: Path) -> None:
    folder = tmp_path / "del"
    folder.mkdir()
    path = tmp_path / "projects.toml"

    ProjectRegistry(path).add(folder, name="a\x7fb")

    assert ProjectRegistry(path).list()[0].name == "a\x7fb"
    assert "\\u007f" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "payload",
    [
        'x"\n[[projects]]\nid = "evil"',
        'x"\nname = "evil"',
        "x\\\n[[projects]]",
        "x\r\n[[projects]]",
    ],
)
def test_a_toml_injection_payload_gives_no_extra_entry(tmp_path: Path, payload: str) -> None:
    first = tmp_path / "one"
    first.mkdir()
    second = tmp_path / "two"
    second.mkdir()
    path = tmp_path / "projects.toml"

    registry = ProjectRegistry(path)
    registry.add(first)
    registry.add(second, name=payload)

    entries = ProjectRegistry(path).list()
    assert len(entries) == 2
    assert {entry.name for entry in entries} == {first.name, payload}
