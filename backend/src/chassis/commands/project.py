"""``chassis init`` and ``deinit``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from ..core import projectconf
from ..core.discovery import (
    STATE_DIR_NAME,
    resolve_meta,
    state_dir_for,
)
from ..core.projectconf import Check
from ..projects.service import CopiedProject, trust_items
from . import common, launcher, output

if TYPE_CHECKING:
    pass


def _print_trust(root: Path) -> None:
    """The items a person would trust here, before ``init`` writes anything."""
    items = trust_items(root)
    print("\nThis folder already has settings that agents and chassis can run:")
    if not items:
        print("  nothing in this folder runs yet")
    for item in items:
        if item["kind"] == "check":
            print(f"  check  {item['repo']}: {item['cmd']}")
        else:
            print(f"  file   {item['path']}")


def _register(root: Path, trusted: bool) -> None:
    """Add the project to the registry the app lists (once), with the trust choice, and say so."""
    reg = launcher.registry()
    found = reg.find(root)
    try:
        entry = found.entry if found is not None and found.kind == "same" else reg.add(root)
    except CopiedProject as exc:
        output.emit([("warn", "project", f"{exc}; add it from the app")])
        return
    if trusted:
        meta = resolve_meta(root) or root / STATE_DIR_NAME
        entry = reg.set_trust(
            entry.id, True, projectconf.checks_hash(projectconf.read(meta).checks)
        )
    word = "already registered" if found is not None and found.kind == "same" else "registered"
    output.emit([("ok", "project", f"{word} {entry.name} ({entry.path})")])
    if not entry.trusted:
        output.emit([("ok", "project", "restricted: trust it from the app")])


def init(args: argparse.Namespace) -> int:
    from ..init import InitRefused, NotARepo, conventions, init_project, onboarding, plan_init

    chosen = args.path or args.root
    path = Path(chosen) if chosen else Path.cwd()
    ask: Callable[[str], str] = common.ask
    interactive = sys.stdin.isatty() and not args.yes
    try:
        if interactive and not args.dry_run:
            onboarding.run(ask=common.ask)
        new_repo = False
        try:
            plan = plan_init(path)
        except NotARepo as refused:
            if not interactive or args.dry_run:
                raise
            output.emit([("warn", "init", str(refused))])
            if not common.confirm("New project: initialise git here?"):
                raise
            new_repo = True
            plan = plan_init(path, new_repo=True)
        git: dict[str, str] = {}
        checks: list[Check] = []
        asking = not plan.conf.git and not plan.conf.checks and not plan.repair
        if asking and args.yes:
            git = conventions.effective_defaults()
        elif asking and interactive and not args.dry_run:
            git = conventions.ask_git(ask, conventions.effective_defaults())
            checks = conventions.ask_checks(ask, conventions.suggest_checks(plan.root))
        if git or checks:
            plan = plan_init(path, git=git, checks=checks, new_repo=new_repo)
        print("\n".join(plan.render()))
        if args.dry_run:
            return 0
        trusted = False
        if interactive:
            _print_trust(plan.root)
            trusted = common.confirm(
                "Trust this folder? Its checks, hooks, MCP servers and agent settings will be used."
            )
        if plan.broad and not args.yes:
            output.emit(
                [("error", "init", "not applied; pass --yes if this really is one project")]
            )
            return common.EXIT_ERROR
        if not plan.changes:
            output.emit([("ok", "init", "nothing to do")])
            _register(plan.root, trusted)
            return common.EXIT_OK
        if not args.yes and not common.confirm("Apply this plan?"):
            output.emit(
                [
                    (
                        "error",
                        "init",
                        "not applied, nothing changed (pass --yes to apply without asking)",
                    )
                ]
            )
            return common.EXIT_ERROR
        init_project(
            path,
            allow_broad=args.yes,
            git=git,
            checks=checks,
            new_repo=new_repo,
        )
        _register(plan.root, trusted)
    except InitRefused as exc:
        output.emit([("error", "init", str(exc))])
        return common.EXIT_USAGE
    output.emit(
        [
            (
                "ok",
                "init",
                "done; restart open Claude Code / OpenCode sessions to load chassis-mem",
            ),
            (
                "warn",
                "init",
                "the first time Claude Code or OpenCode starts in this project it asks you to "
                "trust the folder and to approve the chassis-mem server and the imported memory "
                "files. These are the tool's own security prompts and cannot be skipped: "
                "approve them once.",
            ),
        ]
    )
    return common.EXIT_OK


def deinit(root: Path, yes: bool) -> int:
    from ..init import deinit_project

    plan = deinit_project(root, dry_run=True)
    print("\n".join(plan.render()))
    if plan.changes and not yes and not common.confirm("Remove these?"):
        output.emit([("error", "deinit", "not applied (pass --yes to apply without asking)")])
        return common.EXIT_ERROR
    if plan.changes:
        deinit_project(root)
    output.emit([("ok", "deinit", f".chassis folder kept at {plan.meta}")])
    state = state_dir_for(plan.root, plan.meta)
    if state != plan.meta:
        output.emit([("ok", "deinit", f"runs and queue kept at {state}")])
    return common.EXIT_OK
