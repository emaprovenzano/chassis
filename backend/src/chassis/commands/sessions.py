"""``chassis sessions``: what chassis started, and how to close it."""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from ..core import userdirs
from ..window import (
    running_port,
)
from . import common, output

if TYPE_CHECKING:
    from ..runs.registry import RunRegistry
    from ..sessions.hygiene import Row


def run(args: argparse.Namespace) -> int:
    from ..sessions import hygiene

    # `--all` widens the scan to every registered project, for the list and for `close` alike:
    # without it a `close --stale` looks at one project and says so.
    every = bool(getattr(args, "all", False))
    projects = common.project_registries(args.root, every=every)
    rows = hygiene.collect(projects)
    if args.action != "close":
        return _list(args, rows)
    chosen, code = _choose(args, rows, _scope(projects, every=every))
    if chosen is None:
        return code
    if args.dry_run:
        return _dry_run(chosen)
    return _close(args, chosen)


def _list(args: argparse.Namespace, rows: list[Row]) -> int:
    from ..sessions import hygiene

    if args.json:
        output.emit_json([row.as_dict() for row in rows])
        return common.EXIT_OK
    output.table(
        ("ID", "PROJECT", "KIND", "STATE", "AGE", "LAST"),
        [
            (
                common.short(row.id, 40),
                row.project or "-",
                row.kind,
                row.state,
                common.duration(row.age_s),
                common.ago(row.last_activity),
            )
            for row in rows
        ],
    )
    note = hygiene.cleanup_note(rows)
    if note:
        output.emit([("warn", "clean", f"{note} — `chassis sessions close --stale`")])
    return common.EXIT_OK


def _choose(args: argparse.Namespace, rows: list[Row], scope: str) -> tuple[list[Row] | None, int]:
    """The rows ``close`` acts on, or ``(None, exit code)`` when there is nothing to do."""
    from ..sessions import hygiene

    if args.id:
        chosen = [row for row in rows if row.id == args.id]
        if not chosen:
            output.emit([("error", "sessions", f"no session {args.id!r} here")])
            return None, common.EXIT_ERROR
        return chosen, common.EXIT_OK
    if args.stale:
        chosen = hygiene.cleanup(rows)
        if not chosen:
            output.emit([("ok", "sessions", f"{scope}: nothing stale")])
            return None, common.EXIT_OK
        return chosen, common.EXIT_OK
    if args.all:
        chosen = [row for row in rows if row.kind != "external"]
        if not chosen:
            output.emit([("ok", "sessions", f"{scope}: nothing to close")])
            return None, common.EXIT_OK
        question = f"Close {len(chosen)} session(s)?"
        if not args.yes and not args.dry_run and not common.confirm(question):
            output.emit([("warn", "sessions", "not closed (pass --yes to skip this question)")])
            return None, common.EXIT_ERROR
        return chosen, common.EXIT_OK
    output.emit([("error", "sessions", "name a session id, or use --stale or --all")])
    return None, common.EXIT_USAGE


def _dry_run(chosen: list[Row]) -> int:
    for row in chosen:
        output.emit([("warn", row.state, f"{row.id}  {row.detail} (dry run)")])
    output.emit(
        [("ok", "sessions", f"{len(chosen)} would be closed; run without --dry-run to close")]
    )
    return common.EXIT_OK


def _close(args: argparse.Namespace, chosen: list[Row]) -> int:
    from ..sessions import hygiene

    results = hygiene.close(
        chosen,
        port=running_port(userdirs.state_dir()),
        state_dir=userdirs.state_dir(),
    )
    if args.json:
        output.emit_json([result.as_dict() for result in results])
    else:
        for result in results:
            text = f"{result.id}  {result.state}" + (f"  {result.reason}" if result.reason else "")
            output.emit([("ok" if result.ok else "warn", result.action, text)])
    failed = [result for result in results if not result.ok]
    needs_server = any(
        result.reason and result.reason.startswith("the server is not running") for result in failed
    )
    if needs_server:
        return common.EXIT_NOT_RUNNING
    return common.EXIT_ERROR if failed else common.EXIT_OK


def _scope(projects: list[tuple[str, str, RunRegistry]], *, every: bool) -> str:
    """Which projects a command looked at: said out loud when there is nothing to do.

    "nothing stale" on its own reads like a verdict on everything; with the scope it says what was
    looked at and how to widen it (`--all`).
    """
    names = ", ".join(name for name, _id, _registry in projects) or "this project"
    if every:
        return f"{len(projects)} project(s): {names}"
    return f"project {names} (use --all for every project)"
