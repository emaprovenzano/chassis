"""`chassis context`: scan, plan, apply from the command line; the model asked after an OK."""

from __future__ import annotations

from pathlib import Path

import pytest
from gather_helpers import acme, hash_tree, init_meta, make_service

from chassis import cli
from chassis.commands import context as context_cmd
from chassis.connections.catalog import ConnectionCatalog
from chassis.connections.models_snapshot import ModelsSnapshot, default_snapshot_file
from chassis.core import userdirs
from chassis.engines.probe import HarnessFacts
from facts_helpers import facts_answer


@pytest.fixture()
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    root = acme(tmp_path / "ws")
    init_meta(root)
    service, seen, staging, _ = make_service(root, tmp_path)
    monkeypatch.setattr(context_cmd, "build_service", lambda _root, _meta: service)
    monkeypatch.setattr(context_cmd.common, "confirm", lambda _question: False)
    return root, service, seen


def spy_probes(monkeypatch: pytest.MonkeyPatch, probed: list[str | None]) -> None:
    """Record every connection whose models were asked now."""
    monkeypatch.setattr(
        ConnectionCatalog,
        "refresh_models",
        lambda _self, connection_id=None: probed.append(connection_id) or True,
    )


def test_scan_lists_the_sources_and_calls_no_model(
    project, capsys: pytest.CaptureFixture[str]
) -> None:  # noqa: ANN001
    root, _, seen = project
    assert cli.main(["context", "scan", str(root)]) == 0
    out = capsys.readouterr().out
    assert "workspace/acme-notes:old-context/architecture.md" in out
    assert "chassis or git configuration" in out
    line = next(ln for ln in out.splitlines() if "ops/chassis.toml" in ln)
    assert line.endswith("chassis or git configuration")  # the reason is the last column
    assert seen == []


def test_plan_prints_the_estimate_and_asks_first(
    project, capsys: pytest.CaptureFixture[str]
) -> None:  # noqa: ANN001
    root, service, seen = project
    assert cli.main(["context", "plan", str(root)]) == 1  # the answer to the question is no
    assert "about" in capsys.readouterr().out and seen == []
    assert not service.plan_file.exists()


def test_plan_then_apply_with_yes(project, capsys: pytest.CaptureFixture[str], tmp_path) -> None:  # noqa: ANN001
    root, service, seen = project
    sources = hash_tree(tmp_path / "ws" / "acme-notes")
    assert cli.main(["context", "plan", str(root), "--yes"]) == 0
    assert service.plan_file.is_file() and len(seen) == 1
    assert cli.main(["context", "apply", str(root), "--yes"]) == 0
    out = capsys.readouterr().out
    assert "sources untouched" in out and "done" in out
    assert hash_tree(tmp_path / "ws" / "acme-notes") == sources
    assert cli.main(["context", "scan", str(root)]) == 0


def test_apply_without_a_plan_says_so(project, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: ANN001
    root, _, _ = project
    assert cli.main(["context", "apply", str(root), "--yes"]) == 1
    assert "no plan yet" in capsys.readouterr().err


def test_a_folder_that_is_not_a_project_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    assert cli.main(["context", "scan", str(folder)]) == 2


def test_the_real_wiring_builds_and_scans_without_a_model_call(tmp_path: Path) -> None:
    root = acme(tmp_path / "ws2")
    meta = init_meta(root)
    service = context_cmd.build_service(root, meta)
    assert service.scan()  # the lists on disk are enough: no agent starts


def test_the_context_model_runs_as_extraction_in_default_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from types import SimpleNamespace

    from chassis.sessions.launch import EngineLauncher

    root = acme(tmp_path / "ws-mode")
    meta = init_meta(root)
    called: dict[str, object] = {}

    async def fake_open(self, connection, *, model, permission_mode, cwd, kind, **kw):  # noqa: ANN001, ANN202
        called.update(permission_mode=permission_mode, kind=kind)
        return (SimpleNamespace(id=connection), None, SimpleNamespace())

    monkeypatch.setattr(EngineLauncher, "open", fake_open)
    service = context_cmd.build_service(root, meta)

    asyncio.run(service._open_engine("claude", "m", root))  # noqa: SLF001 - wiring check

    assert called == {"permission_mode": "default", "kind": "extraction"}


def test_a_connection_with_no_models_is_the_only_one_probed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = acme(tmp_path / "ws3")
    meta = init_meta(root)
    probed: list[str | None] = []
    monkeypatch.setattr(ConnectionCatalog, "models", lambda _self, _id: ())
    monkeypatch.setattr(
        ConnectionCatalog,
        "refresh_models",
        lambda _self, connection_id=None: probed.append(connection_id) or True,
    )

    service = context_cmd.build_service(root, meta)
    assert probed == []  # building the service (scan) starts no agent

    service._choose("claude", "")  # noqa: SLF001 - the wiring is what this test checks
    assert probed == ["claude"]


def test_a_list_on_disk_is_used_without_probing_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the server already asked is enough, even with no connection chosen."""
    root = acme(tmp_path / "ws4")
    meta = init_meta(root)
    ModelsSnapshot(default_snapshot_file()).record(
        "claude-pro",
        HarnessFacts.from_dict(facts_answer([("model-a", "Model A")], fork=True)),
    )
    probed: list[str | None] = []
    spy_probes(monkeypatch, probed)

    service = context_cmd.build_service(root, meta)
    chosen = service._choose("", "")  # noqa: SLF001 - the wiring is what this test checks
    assert chosen == ("claude-pro", "model-a")
    assert probed == []


def test_no_connection_chosen_probes_the_first_available_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = acme(tmp_path / "ws5")
    meta = init_meta(root)
    probed: list[str | None] = []
    monkeypatch.setattr(
        ConnectionCatalog,
        "models",
        lambda _self, connection_id: ("model-a",) if connection_id in probed else (),
    )
    spy_probes(monkeypatch, probed)

    service = context_cmd.build_service(root, meta)
    chosen = service._choose("", "")  # noqa: SLF001 - the wiring is what this test checks
    assert chosen == ("claude-pro", "model-a")
    assert probed == ["claude-pro"]  # one agent at most


def test_the_first_connection_that_cannot_answer_gives_way_to_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = acme(tmp_path / "ws6")
    meta = init_meta(root)
    connections = userdirs.connections_file()
    connections.parent.mkdir(parents=True, exist_ok=True)
    connections.write_text(
        '[connections.second]\nharness = "claude-code"\nenabled = true\n',
        encoding="utf-8",
        newline="\n",
    )
    probed: list[str | None] = []
    monkeypatch.setattr(
        ConnectionCatalog,
        "models",
        lambda _self, connection_id: (
            ("model-b",) if connection_id == "second" and "second" in probed else ()
        ),
    )
    spy_probes(monkeypatch, probed)

    service = context_cmd.build_service(root, meta)
    chosen = service._choose("", "")  # noqa: SLF001 - the wiring is what this test checks
    assert chosen == ("second", "model-b")
    assert probed == ["claude-pro", "second"]


def test_a_declined_estimate_names_the_existing_plan(
    project, capsys: pytest.CaptureFixture[str]
) -> None:  # noqa: ANN001
    root, service, _ = project
    assert cli.main(["context", "plan", str(root)]) == 1
    assert str(service.plan_file) not in capsys.readouterr().err
    assert cli.main(["context", "plan", str(root), "--yes"]) == 0
    capsys.readouterr()
    assert cli.main(["context", "plan", str(root)]) == 1
    assert str(service.plan_file) in capsys.readouterr().err
