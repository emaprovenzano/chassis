"""The committed contract files match the code."""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.contract import expected_files

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contract"


@pytest.mark.parametrize("name", sorted(expected_files()))
def test_the_committed_contract_file_is_current(name: str) -> None:
    committed = CONTRACT_DIR / name
    assert committed.is_file(), f"contract/{name} is missing: run scripts/export_contract.py"
    assert committed.read_text(encoding="utf-8") == expected_files()[name], (
        f"contract/{name} is out of date: run `python scripts/export_contract.py` in backend/ "
        "and commit it (a breaking change also bumps core/contract_version.py)"
    )
