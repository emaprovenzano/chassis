"""Run a plan: ``init_project``."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from ..core import projectconf, userdirs
from ..core.discovery import project_id
from ..core.gitutil import GitFailed, git_init
from .agents import _claude_settings, _markdown_block, _mcp_json, _opencode_json
from .meta import (
    _commit_conf,
    _conf_existing,
    _generated_instructions,
    _git_exclude,
    _index_rows,
    _internal_id,
    _meta,
    _meta_gitignore,
    _meta_id,
    _user_memory,
)
from .plan import (
    InitPlan,
    InitRefused,
    Step,
    _layout,
    _step,
    refusal,
)

#: The temp folders a test run may also keep its projects in. Empty by default: the app must not
#: know where pytest puts them, so ``backend/tests/conftest.py`` points it at pytest's base temp.
TEST_TEMP_DIRS: tuple[str, ...] = ()


def _refuse_outside_test_root(target: Path) -> None:
    """A test run never initialises a real folder.

    ``userdirs.check_test_isolation`` covers the config and state folders, not the project a
    command names: a leftover e2e environment once made ``chassis init`` write the workspace's
    agent files with the test user memory. Under ``CHASSIS_TEST_ROOT`` a root is allowed only
    inside that folder or inside the folders ``TEST_TEMP_DIRS`` names (the test harness points
    them at the temp folder pytest uses).
    """
    test_root = os.environ.get(userdirs.TEST_ROOT_ENV, "").strip()
    if not test_root:
        return
    allowed = [Path(test_root).expanduser().resolve()]
    allowed.extend(Path(folder).resolve() for folder in TEST_TEMP_DIRS)
    resolved = target.expanduser().resolve()
    if any(resolved == base or base in resolved.parents for base in allowed):
        return
    raise InitRefused(
        f"refusing {resolved}: it is outside the test root {allowed[0]}, "
        "and a test run never initialises a real project folder"
    )


def init_project(
    path: Path,
    dry_run: bool = False,
    *,
    allow_broad: bool = False,
    git: dict[str, str] | None = None,
    checks: list[projectconf.Check] | None = None,
    new_repo: bool = False,
) -> InitPlan:
    """Initialise (or repair) the project at *path*; ``dry_run`` only returns the plan.

    A folder that is not a git repo and holds none gets ``git init`` only with ``new_repo``.
    """
    return _run(
        path, apply=not dry_run, allow_broad=allow_broad,
        git=git, checks=checks, new_repo=new_repo,
    )  # fmt: skip


def _run(
    path: Path,
    *,
    apply: bool,
    allow_broad: bool,
    git: dict[str, str] | None = None,
    checks: list[projectconf.Check] | None = None,
    new_repo: bool = False,
) -> InitPlan:
    # The specific refusals read first (root, the home folder, the system folders), then the
    # test-run guard: a real folder must never be initialised, whatever it looks like.
    reason = refusal(Path(path).expanduser())
    if reason:
        raise InitRefused(reason)
    _refuse_outside_test_root(Path(path))
    root, chosen, repair, broad, warnings = _layout(Path(path), new_repo)
    _refuse_outside_test_root(root)
    if broad and apply and not allow_broad:
        raise InitRefused(f"{warnings[-1]}; pass --yes to initialise it anyway")
    plan = InitPlan(root, chosen, repair, broad=broad, warnings=warnings)
    plan.pid = project_id(root) or _meta_id(plan) or str(uuid.uuid4())
    plan.state_dir = userdirs.state_dir() / "projects" / plan.pid
    try:
        plan.git_input = projectconf.validate_git(git or {})
        plan.checks_input = projectconf.validate_checks(list(checks or []))
    except projectconf.InvalidConf as exc:
        raise InitRefused(str(exc)) from None
    try:
        if new_repo and not (root / ".git").exists():
            step = Step("create", root / ".git", "git init")
            _step(plan, apply, step, lambda: git_init(root))
        _meta(plan, apply)  # the whole skeleton
        _index_rows(plan, apply)
        _conf_existing(plan, apply)
        _internal_id(plan, apply)
        _commit_conf(plan, apply)
        _meta_gitignore(plan, apply)
    except GitFailed as exc:
        raise InitRefused(str(exc)) from None
    _user_memory(plan, apply)
    _generated_instructions(plan, apply)
    _git_exclude(plan, apply)
    _mcp_json(plan, apply)
    _opencode_json(plan, apply)
    _claude_settings(plan, apply)
    _markdown_block(plan, apply, "CLAUDE.md", imports=True)
    _markdown_block(plan, apply, "AGENTS.md", imports=False)
    return plan


def plan_init(
    path: Path,
    *,
    git: dict[str, str] | None = None,
    checks: list[projectconf.Check] | None = None,
    new_repo: bool = False,
) -> InitPlan:
    """What ``init`` would do; touches nothing."""
    return _run(
        path, apply=False, allow_broad=True, git=git, checks=checks,
        new_repo=new_repo,
    )  # fmt: skip
