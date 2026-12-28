"""Write ``contract/openapi.json``, ``contract/events.schema.json`` and ``contract/VERSION``.

Run from ``backend/``: ``.venv/bin/python scripts/export_contract.py``. A test fails when the
committed files differ from what the code produces.

Rule: a breaking change (a removed or renamed field, a changed type, a removed route) bumps
``CONTRACT_VERSION`` in ``src/chassis/core/contract_version.py``; adding a route or an
optional field does not.
"""

from __future__ import annotations

from pathlib import Path

from chassis.contract import expected_files

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contract"


def main() -> None:
    CONTRACT_DIR.mkdir(exist_ok=True)
    for name, content in expected_files().items():
        (CONTRACT_DIR / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"wrote {CONTRACT_DIR / name}")


if __name__ == "__main__":
    main()
