"""One line in ``server.log`` when a declared dependency is not installed.

A ``uv tool install --editable`` does not install dependencies added after the install: the package
imports what it needs at call time, so a stale install shows up only when a feature is used (the
keyring, in the user's real test). Comparing the declared requirements with what is importable
turns that into one warning at server start.
"""

from __future__ import annotations

import importlib.util
from importlib import metadata

PACKAGE = "chassis-ai"


def _name(requirement: str) -> str:
    """The distribution name of a requirement (``keyring>=25; extra == 'x'`` -> ``keyring``)."""
    head = requirement.split(";", 1)[0].strip()
    for separator in ("[", "<", ">", "=", "!", "~", "(", " "):
        head = head.split(separator, 1)[0]
    return head.strip()


def _modules_of() -> dict[str, list[str]]:
    """Distribution name (lower case) -> the top-level modules it installs."""
    found: dict[str, list[str]] = {}
    try:
        mapping = metadata.packages_distributions()
    except Exception:  # noqa: BLE001 - an unreadable metadata is not worth a crash
        return found
    for module, distributions in mapping.items():
        for distribution in distributions:
            found.setdefault(distribution.lower(), []).append(module)
    return found


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def missing_dependencies() -> list[str]:
    """The declared dependencies of chassis that are not installed, or not importable."""
    try:
        distribution = metadata.distribution(PACKAGE)
    except metadata.PackageNotFoundError:
        return []
    modules = _modules_of()
    missing: list[str] = []
    for requirement in distribution.requires or []:
        if "extra ==" in requirement:
            continue
        name = _name(requirement)
        if not name:
            continue
        try:
            metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        top_level = modules.get(name.lower())
        if top_level and not any(_importable(module) for module in top_level):
            missing.append(name)
    return missing
