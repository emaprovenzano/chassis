"""the tests (and the e2e server) never touch the user's real files.

The fixtures point every home path at a temp dir and set the test marker; these tests check the
marker actually means something, by trying to break it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.connections import keyring_store
from chassis.core import userdirs


def test_the_suite_runs_on_temp_dirs() -> None:
    """The autouse fixture already asserts this for every test; this one names the paths."""
    real = userdirs.real_locations()
    for name, path in userdirs.app_settings_paths(_settings().app).items():
        target = Path(path).resolve()
        for real_name, real_path in real.items():
            assert target != real_path.resolve(), f"{name} is the real {real_name}"
            inside = real_path.resolve() in target.parents
            assert not inside, f"{name} is inside the real {real_name}"


def test_the_guard_refuses_a_real_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(userdirs.TEST_ROOT_ENV, str(tmp_path))
    userdirs.check_test_isolation({"config dir": tmp_path / "config"})  # fine
    with pytest.raises(userdirs.TestIsolationError, match="real config dir"):
        userdirs.check_test_isolation(
            {"config dir": userdirs.real_locations()["config dir"] / "somewhere"}
        )


def test_without_the_marker_the_guard_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(userdirs.TEST_ROOT_ENV)
    userdirs.check_test_isolation({"config dir": userdirs.real_locations()["config dir"]})


def test_the_keyring_is_the_in_memory_one_under_test(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = keyring_store.available()
    assert (state.available, state.kind, state.reason) == (True, None, None)
    keyring_store.set("probe-connection", "a-value")
    assert keyring_store.get("probe-connection") == "a-value"
    assert keyring_store.delete("probe-connection") is True
    assert keyring_store.get("probe-connection") is None
    # dropping the marker without choosing the memory backend is refused, not silently real
    monkeypatch.setenv(userdirs.TEST_ROOT_ENV, "yes")
    monkeypatch.delenv(keyring_store.BACKEND_ENV)
    with pytest.raises(userdirs.TestIsolationError):
        keyring_store.available()


def test_insecure_keyring_backends_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A clear-text backend counts as no keyring at all."""

    class Plaintext:
        pass

    Plaintext.__module__ = "keyrings.alt.file"
    Nope = type("Nope", (), {})
    Nope.__module__ = "keyring.backends.null"

    assert keyring_store._insecure(Plaintext()) is True
    assert keyring_store._insecure(Nope()) is True

    class Secure:
        pass

    Secure.__module__ = "keyring.backends.SecretService"
    assert keyring_store._insecure(Secure()) is False


def _settings():
    from chassis.core.config import Settings

    root = Path.cwd()
    return Settings(root=root, meta_dir=root / "demo-notes", state_dir=root / ".chassis")


def test_real_locations_ignore_the_xdg_variables(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    before = userdirs.real_locations()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    assert userdirs.real_locations() == before


def test_the_macos_real_folders_are_the_linux_ones_and_ignore_xdg(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(userdirs.sys, "platform", "darwin")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    real = userdirs.real_locations()
    assert real["config dir"] == Path.home() / ".config" / "chassis"
    assert real["state dir"] == Path.home() / ".local" / "state" / "chassis"
