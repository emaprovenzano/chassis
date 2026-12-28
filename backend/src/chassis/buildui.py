"""Rebuild the packaged UI, but only from an editable checkout and only when its sources moved.

``chassis start`` uses this so a developer never runs a stale build, while an installed package
(uv tool, pipx) never tries to build: it has no sibling ``frontend/`` next to it.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

FE_DIR_NAME = "frontend"
BUILD_SCRIPT = Path("scripts") / "build-ui.sh"
BUILT_FILE = Path("static") / "index.html"
#: Everything under ``frontend/`` whose change makes the packaged build stale.
FE_INPUTS = ("src", "public", "index.html", "package.json", "package-lock.json")
VITE_GLOB = "vite.config.*"
BUILD_TIMEOUT_S = 600


class BuildFailed(RuntimeError):
    """The UI build failed; the message is what to show the user."""


def package_dir() -> Path:
    """The directory of the ``chassis`` package that is running right now."""
    return Path(__file__).resolve().parent


def checkout_of(directory: Path) -> Path | None:
    """The ``backend/`` directory around *directory* when it is a source checkout.

    A checkout is ``<repo>/backend/src/chassis`` with ``.git`` in ``<repo>``.
    """
    candidate = directory.parent.parent
    if (candidate / "pyproject.toml").is_file() and (candidate.parent / ".git").exists():
        return candidate
    return None


def frontend_of(checkout: Path) -> Path | None:
    """The sibling ``frontend/`` of a checkout, when it is there."""
    found = checkout.parent / FE_DIR_NAME
    return found if (found / "package.json").is_file() else None


def built_ui(directory: Path | None = None) -> Path:
    return (directory or package_dir()) / BUILT_FILE


def _newer(paths: Iterable[Path], reference: Path) -> bool:
    for path in paths:
        try:
            if path.stat().st_mtime_ns > reference.stat().st_mtime_ns:
                return True
        except OSError:
            continue
    return False


def _source_files(frontend: Path) -> Iterator[Path]:
    """Every file whose change makes the build stale: the input trees and the config."""
    for name in FE_INPUTS:
        path = frontend / name
        if path.is_dir():
            yield from (item for item in path.rglob("*") if item.is_file())
        elif path.is_file():
            yield path
    yield from (item for item in sorted(frontend.glob(VITE_GLOB)) if item.is_file())


def sources_changed(frontend: Path, built: Path) -> bool:
    """Whether any UI source is newer than the packaged ``static/index.html``."""
    if not built.is_file():
        return True
    return _newer(_source_files(frontend), built)


def build(frontend: Path, checkout: Path) -> str:
    """Run ``scripts/build-ui.sh``; returns its last output line. Raises :class:`BuildFailed`."""
    script = checkout / BUILD_SCRIPT
    if not script.is_file():
        raise BuildFailed(f"the UI build script is missing: {script}")
    try:
        result = subprocess.run(
            [str(script), str(frontend)],
            capture_output=True,
            text=True,
            timeout=BUILD_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BuildFailed(f"could not run {script}: {exc}") from None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        tail = detail[-1] if detail else f"exit code {result.returncode}"
        raise BuildFailed(f"the UI build failed: {tail}")
    lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
    return lines[-1] if lines else "built"


def maybe_build(
    *,
    directory: Path | None = None,
    enabled: bool = True,
    build_fn: Callable[[Path, Path], str] = build,
) -> tuple[str, str] | None:
    """``(status, text)`` describing what happened, or ``None`` when there is nothing to do.

    ``None`` means “not an editable checkout”: an installed package must never build.
    ``("ok", …)`` means up to date or rebuilt; a failure raises :class:`BuildFailed`.
    """
    if not enabled:
        return None
    checkout = checkout_of(directory or package_dir())
    if checkout is None:
        return None
    frontend = frontend_of(checkout)
    if frontend is None:
        return None
    if not sources_changed(frontend, built_ui(directory or package_dir())):
        return ("ok", "up to date")
    note = build_fn(frontend, checkout)
    return ("ok", f"rebuilt from {frontend} ({note})")
