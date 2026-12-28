"""The registry stores each project's memory id, and fills the missing ones once per start.

``state_dir_for`` keys a project's state folder on the id the repo carries, and refuses an id
another entry already has: so the registry must know the id of every project it lists.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.projects.repository import ProjectRegistry

ID_A = "aaaa-1111-2222-3333-444444444444"
ID_B = "bbbb-1111-2222-3333-444444444444"


def project(folder: Path, ident: str | None) -> Path:
    """A folder with a ``.chassis/chassis.toml``; *ident* is its ``[project] id`` when given."""
    meta = folder / ".chassis"
    meta.mkdir(parents=True)
    body = f'name = "{folder.name}"\n'
    if ident:
        body += f'\n[project]\nid = "{ident}"\n'
    (meta / "chassis.toml").write_text(body, encoding="utf-8", newline="\n")
    return folder


def registry_file(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "projects.toml"
    path.write_text("\n\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return path


def row(ident: str, name: str, path: Path, memory_id: str | None = None) -> str:
    lines = ["[[projects]]", f'id = "{ident}"', f'name = "{name}"', f"path = '{path}'"]
    if memory_id:
        lines.append(f'memory_id = "{memory_id}"')
    return "\n".join(lines)


def test_a_missing_id_is_filled_from_the_folder(tmp_path: Path) -> None:
    root = project(tmp_path / "work" / "shop", ID_A)
    path = registry_file(tmp_path, [row("shop-1", "shop", root)])

    assert ProjectRegistry(path).store_missing_ids() == 1

    assert ProjectRegistry(path).list()[0].memory_id == ID_A
    assert f'memory_id = "{ID_A}"' in path.read_text(encoding="utf-8")


def test_two_entries_reading_the_same_id_both_stay_without_one(tmp_path: Path) -> None:
    one = project(tmp_path / "one", ID_A)
    two = project(tmp_path / "two", ID_A)
    path = registry_file(tmp_path, [row("one-1", "one", one), row("two-1", "two", two)])

    assert ProjectRegistry(path).store_missing_ids() == 0

    assert [entry.memory_id for entry in ProjectRegistry(path).list()] == [None, None]
    assert "memory_id" not in path.read_text(encoding="utf-8")


def test_an_id_another_entry_stores_is_not_filled(tmp_path: Path) -> None:
    one = project(tmp_path / "one", ID_A)
    two = project(tmp_path / "two", ID_A)
    path = registry_file(tmp_path, [row("one-1", "one", one, ID_A), row("two-1", "two", two)])

    assert ProjectRegistry(path).store_missing_ids() == 0

    assert [entry.memory_id for entry in ProjectRegistry(path).list()] == [ID_A, None]


def test_nothing_changes_the_file_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(tmp_path / "work" / "shop", ID_A)
    path = registry_file(tmp_path, [row("shop-1", "shop", root, ID_A)])
    saved: list[object] = []
    monkeypatch.setattr(ProjectRegistry, "_save", lambda self, entries: saved.append(entries))

    assert ProjectRegistry(path).store_missing_ids() == 0

    assert saved == []


def test_a_later_start_fills_what_became_free(tmp_path: Path) -> None:
    """Two folders carrying one id: resolved in chassis (one removed), the other then gets it."""
    one = project(tmp_path / "one", ID_A)
    two = project(tmp_path / "two", ID_A)
    path = registry_file(tmp_path, [row("one-1", "one", one), row("two-1", "two", two)])
    registry = ProjectRegistry(path)
    assert registry.store_missing_ids() == 0

    registry.remove("one-1")
    assert registry.store_missing_ids() == 1

    assert [entry.memory_id for entry in registry.list()] == [ID_A]
