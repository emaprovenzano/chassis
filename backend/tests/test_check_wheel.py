"""scripts/check-wheel.py: the release refuses a wheel without the UI or the licences."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-wheel.py"
spec = importlib.util.spec_from_file_location("check_wheel", SCRIPT)
assert spec is not None and spec.loader is not None
check_wheel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_wheel)

GOOD = (
    "chassis/static/index.html",
    "chassis_ai-1.2.3.dist-info/licenses/LICENSE",
    "chassis_ai-1.2.3.dist-info/licenses/NOTICE",
)


def make(tmp_path: Path, names: tuple[str, ...], version: str = "1.2.3") -> Path:
    wheel = tmp_path / f"chassis_ai-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return wheel


def test_a_complete_wheel_passes(tmp_path: Path) -> None:
    assert check_wheel.problems(make(tmp_path, GOOD), "1.2.3") == []
    assert check_wheel.main([str(make(tmp_path, GOOD)), "1.2.3"]) == 0


def test_a_wheel_without_the_ui_or_a_licence_fails(tmp_path: Path) -> None:
    assert check_wheel.problems(make(tmp_path, GOOD[1:]), None) == [
        "missing from the wheel: chassis/static/index.html"
    ]
    no_notice = make(tmp_path, GOOD[:2])
    assert check_wheel.problems(no_notice, None) == ["missing from the wheel: NOTICE"]
    assert check_wheel.main([str(no_notice)]) == 1


def test_the_wheel_must_be_the_tagged_version(tmp_path: Path) -> None:
    assert check_wheel.problems(make(tmp_path, GOOD), "1.2.4") == [
        "wheel chassis_ai-1.2.3-py3-none-any.whl is not version 1.2.4"
    ]
