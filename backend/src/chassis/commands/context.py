"""``chassis context scan|plan|apply``: gather the AI context a project already has."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from ..core import userdirs
from ..core.config import Settings
from ..core.discovery import NOT_A_PROJECT, discover_root, resolve_meta
from ..engines.base import EngineSession
from ..extraction.service import choose_model
from ..gather.apply import Result
from ..gather.plan import PlanFailed, Row
from ..gather.service import BadSource, Estimate, GatherService, NoModel, NoPlan
from . import common, output


def build_service(root: Path, meta: Path) -> GatherService:
    """The service over the real memory, connections and engines of the project at *root*."""
    from ..connections.catalog import ConnectionCatalog
    from ..engines.acp import AcpEngine
    from ..memory.service import MemoryStack
    from ..memory.usermem import UserMemory
    from ..runs.registry import RunRegistry
    from ..sessions.constants import EXTRACTION
    from ..sessions.launch import EngineLauncher

    settings = Settings(root=root, meta_dir=meta)
    catalog = ConnectionCatalog(settings.connections_file)
    launcher = EngineLauncher(
        registry=RunRegistry(settings.runs_dir, catalog.context_window),
        catalog=catalog,
        cwd=root,
        engine=AcpEngine(catalog.harness_table()),
        meta_dir=meta,
        mcp=None,
        mcp_url=None,
    )

    async def open_engine(connection: str, model: str, cwd: Path) -> EngineSession:
        _, _, engine = await launcher.open(
            connection, model=model, permission_mode="default", cwd=cwd, kind=EXTRACTION
        )
        return engine

    stack = MemoryStack.create(meta, settings.state_dir / "staging.sqlite", root)

    def choose(connection: str, model: str) -> tuple[str, str] | None:
        """Pick the model on the lists on disk; only a connection with no list at all asks its
        agent, and only that one: ``context scan`` starts nothing. With no connection
        chosen, the first one that answers is used, one probe at a time."""
        if connection and not catalog.models(connection):
            catalog.refresh_models(connection)
        chosen = choose_model(catalog, connection, model)
        if chosen is not None or connection:
            return chosen
        for candidate in catalog.connections():
            if not catalog.is_configured(candidate) or not catalog.info(candidate).available:
                continue
            catalog.refresh_models(candidate.id)
            chosen = choose_model(catalog, "", model)
            if chosen is not None:
                return chosen
        return None

    return GatherService(
        root=root,
        meta_dir=meta,
        state_dir=settings.state_dir,
        store=stack.store,
        staging=stack.staging,
        user=UserMemory.default(),
        claude_dir=settings.claude_dir,
        config_file=(settings.app.config_dir or userdirs.config_dir()) / userdirs.CONFIG_FILE,
        choose=choose,
        open_engine=open_engine,
    )


def run(args: argparse.Namespace) -> int:
    root = discover_root(args.path)
    meta = resolve_meta(root)
    if meta is None:
        output.emit([("error", "context", NOT_A_PROJECT)])
        return common.EXIT_USAGE
    service = build_service(root, meta)
    try:
        if args.source and args.action != "apply":
            service.add_sources(args.source)
        if args.action == "scan":
            return _scan(service, args.all)
        if args.action == "plan":
            return asyncio.run(_plan(service, args.all, args.yes))
        return asyncio.run(_apply(service, args.yes))
    except NoModel as exc:
        output.emit([("error", "context", str(exc))])
    except (NoPlan, BadSource) as exc:
        output.emit([("error", "context", str(exc))])
    except PlanFailed as exc:
        output.emit([("error", "context", f"the model's answer was not usable: {exc}")])
    return common.EXIT_ERROR


def _scan(service: GatherService, everything: bool) -> int:
    items = service.scan(everything)
    output.table(
        ("STATE", "KIND", "SIZE", "GUESS", "SOURCE", "REASON"),
        [
            (
                i.state,
                i.source.kind,
                str(i.source.size),
                i.source.guess,
                i.source.label,
                i.source.skipped,
            )
            for i in items
        ],
    )
    if not items:
        output.emit([("ok", "context", "no new or changed sources")])
    return common.EXIT_OK


def _say(estimate: Estimate) -> str:
    return (
        f"{estimate.sources} sources, {estimate.calls} model calls, about {estimate.tokens} "
        f"input tokens on {estimate.connection}/{estimate.model}"
    )


def _go(estimate: Estimate, yes: bool) -> bool:
    """Say what a step will cost and ask; nothing to ask when the model is not needed."""
    if estimate.calls == 0:
        return True
    output.emit([("ok", "estimate", _say(estimate))])
    return yes or common.confirm("Ask the model?")


def _table(rows: list[Row]) -> None:
    output.table(
        ("ACTION", "TARGET", "SOURCE", "REASON"),
        [(r.action, r.target, r.source, r.reason) for r in rows],
    )


async def _plan(service: GatherService, everything: bool, yes: bool) -> int:
    if not _go(service.estimate_plan(everything), yes):
        kept = (
            f"; the existing plan stays: {service.plan_file}" if service.plan_file.exists() else ""
        )
        output.emit(
            [
                (
                    "error",
                    "context",
                    f"no new plan made, no model asked (pass --yes to ask without asking){kept}",
                )
            ]
        )
        return common.EXIT_ERROR
    rows = await service.plan(everything)
    _table(rows)
    output.emit(
        [
            (
                "ok",
                "context",
                f"plan written to {service.plan_file}; edit it, then `chassis context apply`",
            )
        ]
    )
    return common.EXIT_OK


def _summary(results: list[Result]) -> str:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    return ", ".join(f"{n} {status}" for status, n in sorted(counts.items())) or "nothing to do"


async def _apply(service: GatherService, yes: bool) -> int:
    _table(service.read_plan())
    if not _go(service.estimate_apply(), yes):
        output.emit(
            [
                (
                    "error",
                    "context",
                    "not applied, nothing changed (pass --yes to apply without asking)",
                )
            ]
        )
        return common.EXIT_ERROR
    results = await service.apply()
    output.table(
        ("STATUS", "TARGET", "SOURCE", "DETAIL"),
        [(r.status, r.target, r.source, r.detail) for r in results],
    )
    failed = any(r.status == "failed" for r in results)
    output.emit(
        [("error" if failed else "ok", "context", f"{_summary(results)}; sources untouched")]
    )
    return common.EXIT_ERROR if failed else common.EXIT_OK
