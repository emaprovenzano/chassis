"""``models_helper.json``: what every connection last reported, kept for when a probe fails."""

from __future__ import annotations

import json
from pathlib import Path

from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.facts import FactsCache
from chassis.connections.models_snapshot import ModelsSnapshot
from chassis.engines.probe import HarnessFacts
from chassis.runs.schemas import AgentCommand
from facts_helpers import facts_answer

ANSWER = facts_answer(
    [("claude-a-1", "A One"), ("claude-b-2", "B Two")],
    fork=True,
    efforts={"claude-a-1": ["low", "high", "default"]},
    context_windows={"claude-b-2": 400_000},
)


def facts_of(answer: dict) -> HarnessFacts:
    return HarnessFacts.from_dict(answer)


def catalog_with(tmp_path: Path, answer: dict, snapshot: ModelsSnapshot) -> ConnectionCatalog:
    return ConnectionCatalog(
        tmp_path / "connections.toml",
        facts=FactsCache(runner=lambda request: answer),
        models_snapshot=snapshot,
    )


def claude(catalog: ConnectionCatalog):
    # Opening a list never asks the agent: the check does, as the server start does.
    catalog.refresh_models()
    return next(item for item in catalog.list() if item.id == "claude-pro")


def test_a_record_replaces_that_connection_and_keeps_the_others(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    snapshot.record("one", facts_of(facts_answer([("a", "A")])))
    snapshot.record("two", facts_of(facts_answer([("b", "B")], efforts={"b": ["low"]})))
    snapshot.record("one", facts_of(facts_answer([("c", "C")])))

    data = json.loads((tmp_path / "models_helper.json").read_text(encoding="utf-8"))

    assert [m["id"] for m in data["connections"]["one"]["models"]] == ["c"]
    assert data["connections"]["two"]["models"][0]["efforts"] == ["low"]
    assert data["connections"]["two"]["capabilities"]["modes"] == ["default", "plan"]
    assert data["connections"]["one"]["updated"] and data["updated"]
    assert snapshot.facts("two") == facts_of(facts_answer([("b", "B")], efforts={"b": ["low"]}))


def test_the_agents_commands_travel_with_the_models(tmp_path: Path) -> None:
    """The `/` menu has the commands before the first probe of the run."""
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    commands = (
        AgentCommand(name="review", description="Review a change", hint="path"),
        AgentCommand(name="compact", description="Compact the context"),
    )
    facts = facts_of({**facts_answer([("a", "A")]), "commands": [c.model_dump() for c in commands]})

    snapshot.record("claude-pro", facts)

    saved = json.loads((tmp_path / "models_helper.json").read_text(encoding="utf-8"))
    assert saved["connections"]["claude-pro"]["commands"] == [
        {"name": "review", "description": "Review a change", "hint": "path"},
        {"name": "compact", "description": "Compact the context", "hint": None},
    ]
    assert snapshot.facts("claude-pro").commands == commands


def test_an_entry_saved_before_the_commands_has_none(tmp_path: Path) -> None:
    path = tmp_path / "models_helper.json"
    path.write_text(
        json.dumps(
            {
                "updated": "2026-12-06T00:00:00+00:00",
                "connections": {
                    "claude-pro": {
                        "updated": "2026-12-06T00:00:00+00:00",
                        "models": [],
                        "capabilities": {"modes": ["default"]},
                    }
                },
            }
        ),
        encoding="utf-8",
        newline="\n",
    )

    assert ModelsSnapshot(path).facts("claude-pro").commands == ()


def test_a_missing_or_broken_file_is_no_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "models_helper.json"
    snapshot = ModelsSnapshot(path)
    assert snapshot.facts("claude-pro") is None
    path.write_text("{not json", encoding="utf-8", newline="\n")
    assert snapshot.facts("claude-pro") is None


def test_every_good_probe_is_written_with_models_efforts_and_capabilities(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    info = claude(catalog_with(tmp_path, ANSWER, snapshot))

    assert info.models_stale is False
    assert info.capabilities.fork is True
    assert snapshot.facts("claude-pro") == facts_of(ANSWER)
    saved = json.loads((tmp_path / "models_helper.json").read_text(encoding="utf-8"))
    assert saved["connections"]["claude-pro"]["models"][0] == {
        "id": "claude-a-1",
        "label": "A One",
        "efforts": ["low", "high", "default"],
        "context_window": None,
        "section": None,
    }
    # The agent's own context window travels with the models and comes back on the next run
    assert saved["connections"]["claude-pro"]["models"][1]["context_window"] == 400_000
    assert snapshot.facts("claude-pro") == facts_of(ANSWER)


def test_when_the_agent_cannot_be_asked_the_saved_facts_are_used_and_marked(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    claude(catalog_with(tmp_path, ANSWER, snapshot))  # a probe that worked

    info = claude(catalog_with(tmp_path, {"ok": False}, snapshot))

    assert info.models == ["claude-a-1", "claude-b-2"]
    assert info.model_labels["claude-a-1"] == "A One"
    assert info.capabilities.fork is True
    assert info.models_stale is True
    assert snapshot.facts("claude-pro") is not None  # a failure does not overwrite the file


def test_a_fallback_listing_keeps_the_sections_of_the_saved_snapshot(tmp_path: Path) -> None:
    """`opencode models` names no section; the one a good probe learned stays."""
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    good = facts_answer(
        [("opencode-go/glm-5.4", "GLM-5.4")],
        sections={"opencode-go/glm-5.4": "OpenCode Go"},
    )
    claude(catalog_with(tmp_path, good, snapshot))

    fallback = facts_answer([("opencode-go/glm-5.4", "opencode-go/glm-5.4")], fallback=True)
    info = claude(catalog_with(tmp_path, fallback, snapshot))

    assert info.model_sections == {"opencode-go/glm-5.4": "OpenCode Go"}
    assert snapshot.facts("claude-pro") is not None
    saved = json.loads((tmp_path / "models_helper.json").read_text(encoding="utf-8"))
    assert saved["connections"]["claude-pro"]["models"][0]["section"] == "OpenCode Go"


def test_a_fallback_keeps_no_section_for_a_model_it_no_longer_lists(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    good = facts_answer(
        [("opencode-go/glm-5.4", "GLM-5.4")],
        sections={"opencode-go/glm-5.4": "OpenCode Go"},
    )
    claude(catalog_with(tmp_path, good, snapshot))

    fallback = facts_answer([("opencode/free-1", "opencode/free-1")], fallback=True)
    info = claude(catalog_with(tmp_path, fallback, snapshot))

    assert info.model_sections == {}


def test_offered_models_are_what_the_agent_lists_now(tmp_path: Path) -> None:
    """A picker offers the live or saved listing, never only the saved list."""
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    path = tmp_path / "connections.toml"
    path.write_text(
        '[connections.claude-pro]\nmodels = ["old-model"]\n', encoding="utf-8", newline="\n"
    )
    catalog = ConnectionCatalog(
        path,
        facts=FactsCache(runner=lambda request: facts_answer([("new-model", "New Model")])),
        models_snapshot=snapshot,
    )

    before = claude(
        ConnectionCatalog(
            path,
            facts=FactsCache(runner=lambda request: {"ok": False}),
            models_snapshot=ModelsSnapshot(tmp_path / "empty.json"),
        )
    )
    info = claude(catalog)

    assert before.offered_models is None  # never asked: a picker keeps the saved list
    assert info.models == ["old-model"]  # the enabled list is unchanged
    assert info.offered_models == ["new-model"]


def test_no_probe_and_no_snapshot_means_no_models_and_no_fork(tmp_path: Path) -> None:
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")

    info = claude(catalog_with(tmp_path, {"ok": False}, snapshot))

    assert info.models == []
    assert info.models_stale is False
    assert info.capabilities.fork is False


def test_the_context_window_is_the_agents_unless_the_connection_sets_it(tmp_path: Path) -> None:
    """The initialize answer's ``contextWindow`` beats the ``[1m]`` guess."""
    snapshot = ModelsSnapshot(tmp_path / "models_helper.json")
    answer = facts_answer(
        [("claude-opus-5", "Opus 5"), ("claude-sonnet-5", "Sonnet 5")],
        context_windows={"claude-opus-5": 400_000, "claude-sonnet-5": 400_000},
    )
    path = tmp_path / "connections.toml"
    path.write_text(
        '[connections.claude-pro]\ncontext_windows = { "claude-sonnet-5" = 250000 }\n',
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(
        path, facts=FactsCache(runner=lambda request: answer), models_snapshot=snapshot
    )
    claude(catalog)  # one good probe, written to the snapshot

    assert catalog.context_window("claude-pro", "claude-opus-5") == 400_000
    assert catalog.context_window("claude-pro", "claude-sonnet-5") == 250_000
    assert catalog.context_window("claude-pro", "claude-opus-5[1m]") == 1_000_000
