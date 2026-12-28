"""Check a built wheel before it is released: the UI, the licences and the version are inside.

    python scripts/check-wheel.py dist/chassis_ai-X.Y.Z-py3-none-any.whl [expected-version]

Exits 1 with a message for the first thing missing. Standard library only.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

REQUIRED = ("chassis/static/index.html", "LICENSE", "NOTICE")


def problems(wheel: Path, version: str | None) -> list[str]:
    found: list[str] = []
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    for suffix in REQUIRED:
        if not any(name == suffix or name.endswith("/" + suffix) for name in names):
            found.append(f"missing from the wheel: {suffix}")
    if version is not None and f"-{version}-" not in wheel.name:
        found.append(f"wheel {wheel.name} is not version {version}")
    return found


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print(__doc__, file=sys.stderr)
        return 2
    wheel = Path(argv[0])
    if not wheel.is_file():
        print(f"check-wheel: no such wheel: {wheel}", file=sys.stderr)
        return 1
    found = problems(wheel, argv[1] if len(argv) == 2 else None)
    for line in found:
        print(f"check-wheel: {line}", file=sys.stderr)
    if not found:
        print(f"check-wheel: {wheel.name} ok")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
