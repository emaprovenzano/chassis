"""Chassis's own Python starts without the folder it was started in on ``sys.path``."""

from __future__ import annotations

import subprocess
from pathlib import Path

from chassis.core.procs import python_module


def test_python_module_ignores_repo_code_in_the_working_folder(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    (tmp_path / "tomllib.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n", encoding="utf-8"
    )
    (tmp_path / "chassis").mkdir()
    (tmp_path / "chassis" / "__init__.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n", encoding="utf-8"
    )

    done = subprocess.run(
        python_module("chassis", "--help"),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0
    assert not marker.exists()
