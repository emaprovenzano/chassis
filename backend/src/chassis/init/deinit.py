"""Remove what init added; the meta folder is never touched."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from .. import instructions
from ..core import jsonedit, safefs
from ..core.discovery import STATE_DIR_NAME, DiscoveryError, resolve_meta, state_dir_for
from ..core.gitutil import run_git
from .agents import (
    AUTO_MEMORY_KEY,
    SERVER_NAME,
    _instructions_path,
    _opencode_entries,
    _strip_block,
    claude_deny_rules,
    opencode_deny_pattern,
)
from .meta import EXCLUDE_BEGIN, EXCLUDE_END, _git_common_dir
from .plan import InitPlan, InitRefused, Step, _read, _step, _write


def _drop(root: Path, path: Path, new: str | None) -> None:
    if new is None:
        safefs.remove(root, path)
    else:
        _write(root, path, new)


def _edit(
    plan: InitPlan, apply: bool, path: Path, transform: Callable[[str], str | None], note: str
) -> None:
    try:
        text = _read(path, plan.root)
    except InitRefused:  # not a text file of this project: chassis wrote nothing in it
        plan.steps.append(Step("keep", path, "not a plain text file"))
        return
    if text is None:
        return
    try:
        new = transform(text)
    except jsonedit.JsonEditError:
        plan.steps.append(Step("edited", path, "not plain JSON; remove chassis-mem by hand"))
        return
    if new == text:
        return
    if new is None:
        note = f"{note}; nothing else is in it, so the file goes"
    _step(plan, apply, Step("remove", path, note), lambda: _drop(plan.root, path, new))


def _unjson(
    plan: InitPlan,
    apply: bool,
    path: Path,
    remove: Callable[[str], str],
    ignore: tuple[str, ...],
) -> None:
    def transform(text: str) -> str | None:
        new = remove(text)
        return None if jsonedit.is_empty_document(new, ignore) else new

    _edit(plan, apply, path, transform, "chassis-mem")


def _drop_server(text: str, container: str) -> str:
    text = jsonedit.remove_member(text, [container, SERVER_NAME])
    data = jsonedit.get(text, [container])
    return jsonedit.remove_member(text, [container]) if data == {} else text


def _opencode_without_chassis(plan: InitPlan, text: str) -> str:
    text = _drop_server(text, "mcp")
    text = jsonedit.remove_member(text, ["permission", "edit", opencode_deny_pattern()])
    for container in (["permission", "edit"], ["permission"]):
        if jsonedit.get(text, container) == {}:
            text = jsonedit.remove_member(text, container)
    for entry in _opencode_entries(plan):
        text = jsonedit.remove_element(text, ["instructions"], entry)
    return jsonedit.remove_element(text, ["instructions"], _instructions_path(plan))


def _claude_settings_without_chassis(text: str) -> str:
    for rule in claude_deny_rules():
        text = jsonedit.remove_element(text, ["permissions", "deny"], rule)
    if jsonedit.get(text, ["permissions"]) == {}:
        text = jsonedit.remove_member(text, ["permissions"])
    if jsonedit.get(text, [AUTO_MEMORY_KEY]) is False:
        text = jsonedit.remove_member(text, [AUTO_MEMORY_KEY])
    return text


def _remove_files(plan: InitPlan, apply: bool, root: Path, meta: Path) -> None:
    """The generated files go; the project memory and the state stay."""
    generated = instructions.generated_path(root)
    if generated.exists():
        _step(
            plan, apply, Step("remove", generated, "generated"),
            lambda: safefs.remove(root, generated),
        )  # fmt: skip
    kept = root / STATE_DIR_NAME
    if kept.exists():
        plan.steps.append(Step("keep", kept, "the project memory and id: never deleted"))
    try:
        state = state_dir_for(root, meta)
    except DiscoveryError as exc:  # no id, or an id chassis refuses: say why, keep the folder
        plan.steps.append(Step("keep", kept, str(exc)))
        return
    if state.exists() and state != kept:
        plan.steps.append(Step("keep", state, "runs and queue: never deleted"))


def deinit_project(root: Path, dry_run: bool = False) -> InitPlan:
    """Remove what init added; the meta folder is never touched."""
    root = root.resolve()
    meta = resolve_meta(root) or root / STATE_DIR_NAME
    plan = InitPlan(root, meta, removing=True)
    apply = not dry_run
    _unjson(plan, apply, root / ".mcp.json", lambda t: _drop_server(t, "mcpServers"), ())
    opencode = root / "opencode.json"
    _unjson(plan, apply, opencode, lambda t: _opencode_without_chassis(plan, t), ("$schema",))
    _unjson(plan, apply, root / ".claude" / "settings.json", _claude_settings_without_chassis, ())
    for name in ("CLAUDE.md", "AGENTS.md"):
        _edit(plan, apply, root / name, _strip_block, "chassis block")
    _deinit_exclude(plan, apply)
    _remove_files(plan, apply, root, meta)
    return plan


def _deinit_exclude(plan: InitPlan, apply: bool) -> None:
    if not (plan.root / ".git").exists():
        return
    base = _git_common_dir(plan.root)
    raw = (
        run_git(plan.root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
        or ""
    ).strip()
    path = Path(raw) if raw else None
    try:
        text = _read(path, base) if path and base else None
    except InitRefused:
        return
    if base is None or path is None or text is None or EXCLUDE_BEGIN not in text:
        return
    pattern = re.compile(rf"{re.escape(EXCLUDE_BEGIN)}.*?{re.escape(EXCLUDE_END)}\n?", re.S)
    _step(
        plan, apply, Step("remove", path, "chassis block"),
        lambda: _write(base, path, pattern.sub("", text, count=1)),
    )  # fmt: skip
