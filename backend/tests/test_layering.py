"""`core/` is the bottom layer: it imports the standard library, third parties and itself only."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "chassis"
CORE = PACKAGE / "core"
ENGINES = PACKAGE / "engines"


def _imports(path: Path) -> list[str]:
    """Every module a file imports, as an absolute dotted name (relative ones resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = ["chassis", *path.relative_to(PACKAGE).parts[:-1]]
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                found.append(node.module or "")
            else:
                base = package[: len(package) - (node.level - 1)]
                found.append(".".join([*base, *([node.module] if node.module else [])]))
    return found


def test_core_imports_no_feature() -> None:
    offenders = [
        f"{path.name}: {name}"
        for path in sorted(CORE.glob("*.py"))
        for name in _imports(path)
        if name.startswith("chassis") and not name.startswith("chassis.core")
    ]
    assert offenders == []


def test_engines_import_no_feature() -> None:
    """``engines/`` knows the protocol and the agent, not the features that configure them."""
    offenders = [
        f"{path.name}: {name}"
        for path in sorted(ENGINES.rglob("*.py"))
        for name in _imports(path)
        if name.startswith(("chassis.init", "chassis.connections"))
    ]
    assert offenders == []
