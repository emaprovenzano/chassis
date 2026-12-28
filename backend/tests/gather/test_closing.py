"""Closed spec ids: the new ``S-NNNNN`` form and the old ``T-NNN`` one."""

from __future__ import annotations

from chassis.gather.closing import ID_IN_TEXT_RE, spec_id


def test_closing_finds_both_id_forms_in_text() -> None:
    assert spec_id("S-00003-001.md") == "S-00003-001"
    assert spec_id("S-00075-001.md") == "S-00075-001"
    for ident in ("S-00003-001", "S-00075-001"):
        found = ID_IN_TEXT_RE.search(f"Merge {ident}: the thing")
        assert found is not None and found.group(1) == ident
