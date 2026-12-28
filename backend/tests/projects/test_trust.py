"""The trust record: one choice per project and the checks it accepts."""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.core.projectconf import Check, checks_hash
from chassis.projects.errors import ProjectRestricted
from chassis.projects.repository import ProjectRegistry


def project(root: Path, ident: str = "aaaa-1111-2222-3333-444444444444") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    meta = root / ".chassis"
    meta.mkdir()
    (meta / "chassis.toml").write_text(
        f'name = "{root.name}"\n\n[project]\nid = "{ident}"\n', encoding="utf-8", newline="\n"
    )
    return root


def test_checks_hash_is_none_without_checks_and_keeps_the_order() -> None:
    assert checks_hash([]) is None
    checks = [Check(".", "pytest"), Check("src", "ruff check")]
    digest = checks_hash(checks)
    assert digest is not None and len(digest) == 64
    assert digest == checks_hash([Check(".", "pytest"), Check("src", "ruff check")])
    assert digest != checks_hash(list(reversed(checks)))


def test_a_new_entry_is_restricted(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "projects.toml")

    entry = registry.add(project(tmp_path / "app"))

    assert entry.trusted is False
    assert entry.checks_accepted is None
    stored = (tmp_path / "projects.toml").read_text(encoding="utf-8")
    assert "trusted" not in stored and "checks_accepted" not in stored


def test_trusting_accepts_the_checks_and_restricting_clears_them(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "projects.toml")
    entry = registry.add(project(tmp_path / "app"))

    trusted = registry.set_trust(entry.id, True, "a" * 64)
    assert trusted.trusted is True and trusted.checks_accepted == "a" * 64
    assert "trusted = true" in (tmp_path / "projects.toml").read_text(encoding="utf-8")
    assert registry.accept_checks(entry.id, "b" * 64).checks_accepted == "b" * 64

    restricted = registry.set_trust(entry.id, False, None)
    assert restricted.trusted is False and restricted.checks_accepted is None
    stored = (tmp_path / "projects.toml").read_text(encoding="utf-8")
    assert "trusted" not in stored and "checks_accepted" not in stored


def test_a_restricted_project_cannot_accept_checks(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "projects.toml")
    entry = registry.add(project(tmp_path / "app"))

    with pytest.raises(ProjectRestricted):
        registry.accept_checks(entry.id, "a" * 64)


def test_relocate_clears_the_trust(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "projects.toml")
    entry = registry.add(project(tmp_path / "app"))
    registry.set_trust(entry.id, True, "a" * 64)
    moved = project(tmp_path / "moved", ident=entry.memory_id or "")

    relocated = registry.relocate(entry.id, moved)

    assert relocated.trusted is False and relocated.checks_accepted is None
