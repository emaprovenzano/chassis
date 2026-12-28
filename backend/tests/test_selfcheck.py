"""A dependency added after an editable install shows up in server.log."""

from __future__ import annotations

from importlib import metadata

import pytest

from chassis import selfcheck


class FakeDistribution:
    requires = ["keyring>=25.0", "claude-agent-sdk>=0.2.168; extra == 'dev'", "typing-extensions"]


def test_a_dependency_that_is_not_installed_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def version(name: str) -> str:
        if name == "keyring":
            raise metadata.PackageNotFoundError(name)
        return "1.0"

    monkeypatch.setattr(selfcheck.metadata, "distribution", lambda name: FakeDistribution())
    monkeypatch.setattr(selfcheck.metadata, "version", version)
    monkeypatch.setattr(
        selfcheck, "_modules_of", lambda: {"typing-extensions": ["typing_extensions"]}
    )
    monkeypatch.setattr(selfcheck, "_importable", lambda module: module == "typing_extensions")
    assert selfcheck.missing_dependencies() == ["keyring"]


def test_a_dependency_whose_module_does_not_import_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(selfcheck.metadata, "distribution", lambda name: FakeDistribution())
    monkeypatch.setattr(selfcheck.metadata, "version", lambda name: "1.0")
    monkeypatch.setattr(selfcheck, "_modules_of", lambda: {"keyring": ["keyring"]})
    monkeypatch.setattr(selfcheck, "_importable", lambda module: False)
    assert selfcheck.missing_dependencies() == ["keyring"]


def test_a_complete_install_reports_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selfcheck.metadata, "distribution", lambda name: FakeDistribution())
    monkeypatch.setattr(selfcheck.metadata, "version", lambda name: "1.0")
    monkeypatch.setattr(selfcheck, "_modules_of", lambda: {})
    monkeypatch.setattr(selfcheck, "_importable", lambda module: True)
    assert selfcheck.missing_dependencies() == []


def test_the_requirement_name_is_the_distribution() -> None:
    assert selfcheck._name("keyring>=25.0") == "keyring"
    assert selfcheck._name('claude-agent-sdk>=0.2.168; extra == "dev"') == "claude-agent-sdk"
    assert selfcheck._name("uvicorn[standard]>=0.30") == "uvicorn"
