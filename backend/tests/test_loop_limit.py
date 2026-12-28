"""Machine-wide settings in ``config.toml``: the channel loop limit.

It used to sit in each project's ``chassis.toml``; S-00042 moved it here and S-00037 dropped the
one-time copy (no registered project had the old key). A leftover ``[channels]`` table in a
project is never read.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from chassis.core import projectconf, userdirs

META = "chassis.toml"


def _meta(tmp_path: Path, text: str) -> Path:
    meta = tmp_path / "proj-notes"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / META).write_text(text, encoding="utf-8", newline="\n")
    return meta


def _config(tmp_path: Path) -> Path:
    return tmp_path / "config" / userdirs.CONFIG_FILE


def _read(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_loop_limit_defaults_and_a_project_value_is_not_read(tmp_path: Path) -> None:
    config = _config(tmp_path)
    _meta(tmp_path, 'name = "p"\n\n[channels]\nloop_limit = 7\n')

    assert userdirs.loop_limit(config) == projectconf.DEFAULT_LOOP_LIMIT


def test_set_loop_limit_validates(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert userdirs.set_loop_limit(config, 5) == 5
    assert userdirs.loop_limit(config) == 5
    with pytest.raises(projectconf.InvalidConf):
        userdirs.set_loop_limit(config, 0)
    assert userdirs.loop_limit(config) == 5
