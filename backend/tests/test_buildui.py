"""``chassis start`` rebuilds the UI only from a checkout, and only when a source moved."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Bound at import time: the suite's autouse fixture patches the module attribute, so that a test
# never really runs ``npm`` (see tests/conftest.py).
from chassis.buildui import BuildFailed, build, maybe_build, sources_changed


def checkout(base: Path) -> tuple[Path, Path, Path]:
    """``(backend, frontend, built file)`` laid out like the real repo, sources one hour old."""
    (base / ".git").mkdir(parents=True)
    repo = base / "backend"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("[project]\n", encoding="utf-8", newline="\n")
    frontend = base / "frontend"
    (frontend / "src").mkdir(parents=True)
    (frontend / "index.html").write_text("<div id=root></div>", encoding="utf-8", newline="\n")
    (frontend / "package.json").write_text("{}", encoding="utf-8", newline="\n")
    source = frontend / "src" / "main.tsx"
    source.write_text("export {}\n", encoding="utf-8", newline="\n")
    built = repo / "src" / "chassis" / "static" / "index.html"
    built.parent.mkdir(parents=True)
    built.write_text("<html></html>", encoding="utf-8", newline="\n")
    old = built.stat().st_mtime - 3600
    for path in (source, frontend / "index.html", frontend / "package.json"):
        os.utime(path, (old, old))
    return repo, frontend, built


def test_an_installed_package_never_builds(tmp_path: Path) -> None:
    installed = tmp_path / "lib" / "python3.12" / "site-packages" / "chassis"
    installed.mkdir(parents=True)
    assert maybe_build(directory=installed, build_fn=lambda *_: pytest.fail("built")) is None


def test_an_up_to_date_checkout_is_not_built(tmp_path: Path) -> None:
    repo, frontend, built = checkout(tmp_path)
    result = maybe_build(
        directory=repo / "src" / "chassis", build_fn=lambda *_: pytest.fail("built")
    )
    assert result == ("ok", "up to date")


def test_a_newer_source_rebuilds(tmp_path: Path) -> None:
    repo, frontend, built = checkout(tmp_path)
    newer = built.stat().st_mtime + 60
    os.utime(frontend / "src" / "main.tsx", (newer, newer))
    calls: list[tuple[Path, Path]] = []

    status, text = maybe_build(
        directory=repo / "src" / "chassis",
        build_fn=lambda fe, checkout_dir: (calls.append((fe, checkout_dir)), "built")[1],
    )

    assert status == "ok" and "rebuilt from" in text
    assert calls == [(frontend, repo)]


def test_no_build_option_is_honoured(tmp_path: Path) -> None:
    repo, _frontend, built = checkout(tmp_path)
    os.utime(built, (1, 1))  # stale
    assert maybe_build(directory=repo / "src" / "chassis", enabled=False) is None


@pytest.mark.skipif(sys.platform == "win32", reason="the build script is a POSIX shell script")
def test_a_failing_build_is_reported_with_its_last_line(tmp_path: Path) -> None:
    repo, frontend, _built = checkout(tmp_path)
    with pytest.raises(BuildFailed, match="build script is missing"):
        build(frontend, repo)  # no scripts/build-ui.sh at all
    script = repo / "scripts" / "build-ui.sh"
    script.parent.mkdir()
    script.write_text(
        "#!/bin/sh\necho 'no space left' >&2\nexit 1\n", encoding="utf-8", newline="\n"
    )
    script.chmod(0o755)
    with pytest.raises(BuildFailed, match="no space left"):
        build(frontend, repo)


def test_sources_changed_covers_index_and_vite_config(tmp_path: Path) -> None:
    repo, frontend, built = checkout(tmp_path)
    assert sources_changed(frontend, built) is False
    newer = built.stat().st_mtime + 60
    os.utime(frontend / "index.html", (newer, newer))
    assert sources_changed(frontend, built) is True
    (frontend / "vite.config.ts").write_text("export {}\n", encoding="utf-8", newline="\n")
    os.utime(frontend / "vite.config.ts", (newer, newer))
    assert sources_changed(frontend, built) is True
