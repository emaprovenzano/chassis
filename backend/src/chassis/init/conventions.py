"""Git conventions and checks asked when a project is set up (CLI questions, UI suggestions)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from ..core import projectconf, userdirs
from ..core.gitutil import repo_dirs
from ..core.projectconf import Check

Ask = Callable[[str], str]


def suggest_checks(root: Path) -> list[Check]:
    """One suggested check per repo, from ``pyproject.toml`` / ``package.json``. Never runs them."""
    repos = [(rel, path) for rel, path in repo_dirs(root) if rel == "." or not rel.startswith(".")]
    found: list[Check] = []
    for rel, directory in repos or [(".", root)]:
        commands: list[str] = []
        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            if "ruff" in text:
                commands.append("uv run ruff check .")
            if "pytest" in text:
                commands.append("uv run pytest -q")
        package = directory / "package.json"
        if package.is_file():
            try:
                scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
            except (OSError, ValueError, AttributeError):
                scripts = {}
            commands += [f"npm run {name}" for name in ("lint", "build") if name in scripts]
            if "vitest" in package.read_text(encoding="utf-8", errors="replace"):
                commands.append("npx vitest run")
            elif "test" in scripts:
                commands.append("npm test")
        if commands:
            found.append(Check(rel, " && ".join(commands)))
    return found


def effective_defaults() -> dict[str, str]:
    return projectconf.validate_git(userdirs.defaults_git())


def _choose(ask: Ask, question: str, options: list[str], default: str | None) -> str | None:
    """Numbered choice; Enter takes the default, ``-`` leaves the setting unset."""
    shown = "  ".join(f"[{n}] {o}" for n, o in enumerate(options, 1))
    mark = f" (Enter = {default})" if default else ""
    answer = ask(f"{question}\n  {shown}  [-] leave unset{mark}: ").strip()
    if not answer:
        return default
    if answer == "-":
        return None
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return options[int(answer) - 1]
    return answer


def ask_git(ask: Ask, defaults: dict[str, str]) -> dict[str, str]:
    branches = [*projectconf.BRANCH_CHOICES[:2], "custom", "main"]
    picked = _choose(
        ask, "Branch names for new work:", branches, defaults.get("branch_pattern") or None
    )
    if picked == "custom":
        picked = ask("  Custom pattern (use {type} {ticket} {slug}): ").strip() or None
    style = _choose(
        ask, "Commit messages:", list(projectconf.COMMIT_STYLES), defaults.get("commit_style")
    )
    merge = _choose(ask, "How to merge:", list(projectconf.MERGES), defaults.get("merge"))
    push = _choose(ask, "Push:", list(projectconf.PUSHES), defaults.get("push"))
    chosen = {"branch_pattern": picked, "commit_style": style, "merge": merge, "push": push}
    return projectconf.validate_git({k: v for k, v in chosen.items() if v})


def ask_checks(ask: Ask, suggested: list[Check]) -> list[Check]:
    """Confirm each suggested check, then offer to add more (empty repo ends)."""
    checks: list[Check] = []
    for check in suggested:
        answer = ask(f"Definition of done for {check.repo}: `{check.cmd}`. Use it? [Y/n] ")
        if answer.strip().lower() not in ("n", "no"):
            checks.append(check)
    while True:
        repo = ask("Another check: repo path (Enter to finish): ").strip()
        if not repo:
            break
        cmd = ask("  command: ").strip()
        if cmd:
            checks.append(Check(repo, cmd))
    return projectconf.validate_checks(checks)
