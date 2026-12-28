"""Connections on a harness: availability, the harness metadata and capabilities."""

from __future__ import annotations

from pathlib import Path

import pytest

import chassis.engines.harnesses as harnesses_module
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.facts import FactsCache
from chassis.engines.harnesses import load_harnesses
from facts_helpers import facts_answer

HARNESSES_TOML = """
[[harnesses]]
id = "fake"
label = "Fake Agent"
command = "fake-agent"
args = ["acp"]
docs = "https://example.invalid/fake"
license = "MIT"
verified = false
via = "binary"

[[harnesses]]
id = "opencode"
label = "OpenCode"
command = "opencode"
args = ["acp"]
docs = "https://opencode.ai/docs/acp/"
license = "MIT"
verified = true
via = "binary"
"""

CONNECTIONS_TOML = """
[connections.fake]
label = "Fake"
harness = "fake"
models = ["fake-model"]

[connections.mystery]
label = "Mystery"
harness = "nope"

[connections.discovered]
label = "Discovered"
harness = "opencode"
enabled = true
"""


def stub_facts(request: dict) -> dict:
    """The probe child: OpenCode lists one model and can fork; the fake agent does not answer."""
    if request["harness"] == "opencode":
        return facts_answer([("prov/discovered", "Discovered")], fork=True)
    return {"ok": False}


@pytest.fixture()
def catalog(tmp_path: Path) -> ConnectionCatalog:
    harnesses_file = tmp_path / "harnesses.toml"
    harnesses_file.write_text(HARNESSES_TOML, encoding="utf-8", newline="\n")
    connections_file = tmp_path / "connections.toml"
    connections_file.write_text(CONNECTIONS_TOML, encoding="utf-8", newline="\n")
    return ConnectionCatalog(
        connections_file,
        harnesses=load_harnesses(harnesses_file),
        facts=FactsCache(runner=stub_facts),
    )


def found(*commands: str):
    def which(command: str, path: str | None = None) -> str | None:
        return f"/usr/bin/{command}" if command in commands else None

    return which


def test_an_installed_agent_is_available(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harnesses_module.shutil, "which", found("fake-agent"))
    info = catalog.info(catalog.get("fake"))

    assert info.available is True
    assert info.reason is None
    assert info.harness == "fake"
    assert info.harness_label == "Fake Agent"
    assert info.harness_verified is False
    assert info.harness_installed is True
    assert info.docs_url == "https://example.invalid/fake"
    assert info.models == ["fake-model"]
    assert info.capabilities.fork is False
    assert info.capabilities.write_guard == "policy"


def test_a_missing_agent_is_unavailable_with_its_docs(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harnesses_module.shutil, "which", found())
    info = catalog.info(catalog.get("fake"))

    assert info.available is False
    assert "not installed" in (info.reason or "")
    assert "fake-agent" in (info.reason or "")
    assert info.harness_installed is False
    assert info.docs_url == "https://example.invalid/fake"


def test_an_unknown_agent_is_unavailable(catalog: ConnectionCatalog) -> None:
    info = catalog.info(catalog.get("mystery"))

    assert info.available is False
    assert "unknown harness" in (info.reason or "")
    assert info.harness == "nope"


def test_models_come_from_discovery_when_the_profile_has_none(
    catalog: ConnectionCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harnesses_module.shutil, "which", found("opencode"))
    # Reading a list never asks the agent: the check does.
    catalog.refresh_models()
    info = catalog.info(catalog.get("discovered"))

    assert info.models == ["prov/discovered"]
    assert info.model_labels == {"prov/discovered": "Discovered"}
    assert catalog.models("discovered") == ("prov/discovered",)


def test_a_profile_model_list_wins_over_discovery(catalog: ConnectionCatalog) -> None:
    assert catalog.models("fake") == ("fake-model",)


def test_capabilities_come_from_the_probe_and_default_to_no_fork(
    catalog: ConnectionCatalog,
) -> None:
    # A read no longer asks the agent: the check does, as the server start does.
    catalog.refresh_models()
    probed = catalog.info(catalog.get("discovered")).capabilities
    assert probed.fork is True and probed.modes == ["default", "plan"]
    assert catalog.info(catalog.get("fake")).capabilities.fork is False  # it did not answer


def test_the_builtin_opencode_connection_exists(catalog: ConnectionCatalog) -> None:
    connection = catalog.get("opencode")

    assert connection.harness == "opencode"
    assert connection.models == ()


def test_harness_table_is_exposed(catalog: ConnectionCatalog) -> None:
    assert [harness.id for harness in catalog.harness_table().list()] == ["fake", "opencode"]


def test_an_unknown_connection_has_no_models(catalog: ConnectionCatalog) -> None:
    assert catalog.models("nope") == ()
