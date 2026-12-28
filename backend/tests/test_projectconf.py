"""Project conventions: ``[git]`` and ``[[checks]]`` of ``chassis.toml``."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from chassis.core.projectconf import (
    Check,
    InvalidConf,
    ProjectConf,
    checks_hash,
    from_data,
    read,
    validate_checks,
    validate_loop_limit,
    write,
)


def test_a_missing_file_is_an_empty_conf(tmp_path: Path) -> None:
    assert read(tmp_path) == ProjectConf()


def test_write_and_read_keep_the_other_keys(tmp_path: Path) -> None:
    (tmp_path / "chassis.toml").write_text(
        'name = "demo"\n\n[git]\nmerge = "no-ff"\n', encoding="utf-8", newline="\n"
    )
    write(tmp_path, tmp_path, checks=[Check("be", "pytest")])
    text = (tmp_path / "chassis.toml").read_text(encoding="utf-8")
    assert 'name = "demo"' in text
    assert 'merge = "no-ff"' in text
    assert read(tmp_path).checks == [Check("be", "pytest")]


@pytest.mark.parametrize("bad", [0, -1, 1001, "20", 2.5, True])
def test_a_bad_limit_is_refused(bad: object) -> None:
    with pytest.raises(InvalidConf):
        validate_loop_limit(bad)


@pytest.mark.parametrize("repo", ["/abs", "C:\\abs", "C:/abs", "\\\\host\\share", "../up", ""])
def test_a_check_repo_must_be_a_relative_path_on_every_system(repo: str) -> None:
    with pytest.raises(InvalidConf):
        validate_checks([Check(repo, "x")])


def test_a_check_chassis_would_refuse_is_dropped_not_kept() -> None:
    conf = from_data(
        {
            "checks": [
                {"repo": ".", "cmd": "pytest"},
                {"repo": "../outside", "cmd": "touch /tmp/x"},
                {"repo": "src", "cmd": "line one\nline two"},
                {"repo": ".", "cmd": ""},
            ]
        }
    )

    assert conf.checks == [Check(".", "pytest")]


def test_checks_hash_is_the_same_for_the_same_checks_in_order() -> None:
    checks = [Check(".", "pytest"), Check("src", "ruff check")]
    assert checks_hash(checks) == checks_hash([Check(".", "pytest"), Check("src", "ruff check")])
    assert checks_hash(checks) != checks_hash(list(reversed(checks)))
    assert checks_hash([]) is None


@pytest.mark.parametrize("char", ["\r", "\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\x00", "\x1b"])
def test_a_check_command_with_a_control_character_is_refused(char: str) -> None:
    with pytest.raises(InvalidConf, match="one-line command"):
        validate_checks([Check(".", f"pytest{char}--maxfail=1")])


def test_a_tab_in_a_check_command_is_accepted() -> None:
    assert validate_checks([Check(".", "gofmt\t-l .")]) == [Check(".", "gofmt\t-l .")]


@pytest.mark.parametrize("char", ["\r", "\x0b", "\x1c", "\x85", "\u2028", "\x00", "\x1b"])
def test_a_check_repo_with_a_control_character_is_refused(char: str) -> None:
    with pytest.raises(InvalidConf, match="bad repo path"):
        validate_checks([Check(f"src{char}x", "pytest")])


def test_from_data_drops_every_control_character_with_an_event(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="chassis")
    data = {
        "checks": [
            {"repo": ".", "cmd": "pytest"},
            {"repo": ".", "cmd": "bad\recho x"},
            {"repo": "src", "cmd": "bad\x1becho x"},
            {"repo": "web", "cmd": "npm test"},
        ]
    }

    conf = from_data(data)

    assert conf.checks == [Check(".", "pytest"), Check("web", "npm test")]
    invalid = [
        record for record in caplog.records if getattr(record, "event", "") == "check.invalid"
    ]
    assert len(invalid) == 2
