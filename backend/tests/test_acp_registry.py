"""scripts/acp_registry.py keeps the npm form when it refreshes the harness table."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "acp_registry.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("acp_registry", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def entry(*, binary: bool = False) -> dict[str, object]:
    distribution: dict[str, object] = {"npx": {"package": "@x/agent@1.2.3", "args": ["--acp"]}}
    if binary:
        distribution["binary"] = {"linux-x86_64": {"cmd": "./agent-bin", "args": []}}
    return {"distribution": distribution}


def test_an_npm_package_with_a_known_bin_becomes_an_npm_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = load()
    monkeypatch.setattr(registry, "npm_bin", lambda package: "agent")
    assert registry.command_for(entry()) == ("agent", ["--acp"], "npm", "@x/agent@1.2.3")


def test_an_unknown_bin_stays_npx(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = load()
    monkeypatch.setattr(registry, "npm_bin", lambda package: None)
    assert registry.command_for(entry()) == ("npx", ["-y", "@x/agent@1.2.3", "--acp"], "npx", "")


def test_a_row_already_on_npm_ignores_a_binary_distribution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = load()
    monkeypatch.setattr(registry, "npm_bin", lambda package: "agent")
    monkeypatch.setattr(registry, "linux_target", lambda: "linux-x86_64")
    assert registry.command_for(entry(binary=True))[2] == "binary"
    assert registry.command_for(entry(binary=True), prefer_npm=True)[2] == "npm"


def test_the_rendered_table_carries_the_package() -> None:
    registry = load()
    row = {
        "id": "x",
        "label": "X",
        "command": "agent",
        "args": ["--acp"],
        "package": "@x/agent@1.2.3",
        "docs": "",
        "license": "MIT",
        "verified": False,
        "via": "npm",
        "profile": "generic",
        "requires": ["node", "npm"],
        "config_dir_env": "",
        "supports_endpoint": False,
        "login_hint": "",
        "resume_command": "",
    }
    text = registry.render([row], "abc")
    assert 'package = "@x/agent@1.2.3"' in text and 'via = "npm"' in text


def test_the_script_keeps_the_codex_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = load()
    codex = registry.existing_rows(registry.TARGET)["codex"]
    assert codex["profile"] == "codex"
    monkeypatch.setattr(registry, "AGENTS", ("codex-acp",))
    monkeypatch.setattr(registry, "CHASSIS_ONLY", ())
    monkeypatch.setattr(
        registry,
        "fetch_json",
        lambda _url: {
            "name": "Codex",
            "distribution": {"npx": {"package": "@x/codex@1.0.0", "args": []}},
        },
    )
    monkeypatch.setattr(registry, "npm_bin", lambda _package: "codex-acp")

    rows = registry.build_rows({"codex": codex})

    assert [row["profile"] for row in rows] == ["codex"]


def test_the_rows_only_chassis_knows_come_back_unchanged_and_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = load()
    monkeypatch.setattr(registry, "fetch_json", lambda _url: entry())
    monkeypatch.setattr(registry, "npm_bin", lambda _package: "agent")
    antigravity = {
        "id": "antigravity",
        "label": "Antigravity",
        "command": "agy",
        "args": ["acp"],
        "docs": "https://antigravity.google",
        "license": "proprietary",
        "verified": True,
        "via": "binary",
        "profile": "antigravity",
        "requires": ["agy"],
        "config_dir_env": "",
        "supports_endpoint": False,
        "login_hint": "agy login",
        "usage": "antigravity-quota",
        "resume_command": "cd {cwd} && agy --conversation {id}",
        "kept": "as it is",
    }
    custom = {
        "id": "custom-acp",
        "label": "Custom ACP agent",
        "command": "",
        "args": [],
        "docs": "",
        "license": "",
        "verified": False,
        "via": "binary",
        "profile": "generic",
        "requires": [],
        "config_dir_env": "",
        "supports_endpoint": False,
        "login_hint": "",
        "resume_command": "",
    }

    rows = registry.build_rows({"antigravity": antigravity, "custom-acp": custom})

    assert [row["id"] for row in rows[-2:]] == ["antigravity", "custom-acp"]
    assert rows[-2:] == [antigravity, custom]
