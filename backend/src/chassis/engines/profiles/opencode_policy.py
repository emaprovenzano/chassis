"""OpenCode's native permissions, passed process-locally in ``OPENCODE_CONFIG_CONTENT``.

It is policy, not a sandbox: OpenCode runs with the user's own permissions, and a ``deny`` in our
rules only stops the agent itself. Nothing is written to ``opencode.json``; the inline value is
the highest-priority ordinary config source OpenCode merges at startup, so it is merged with any
inherited value and our rules win on the keys they name.

Chassis approvals still exist for every request the agent raises: this config decides when
OpenCode raises one. A reasoning session may edit only under the project's meta dir; the memory
rule comes last so it wins the last-match rule.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .links import links_into

ENV_VAR = "OPENCODE_CONFIG_CONTENT"
#: An MCP entry switched off: the project's own opencode.json entry of that name loads no server.
#: The inline config outranks the project file (opencode.ai/docs/config, "Config precedence").
#: It must be a whole entry: OpenCode 2.1.4 drops an enabled-only one ("omitted enabled-only
#: legacy MCP entry") and the project's copy keeps loading.
OFF: dict[str, Any] = {"type": "local", "command": ["chassis", "mem", "mcp"], "enabled": False}
PLAN_MODE = "plan"
REASONING = "reasoning"
WORKER = "worker"
#: Actions that touch the machine or the network: each one asks the user.
ASK_ACTIONS = (
    "edit",
    "bash",
    "webfetch",
    "websearch",
    "task",
    "todowrite",
    "question",
    "skill",
    "external_directory",
    "doom_loop",
)
#: OpenCode's Code Mode: one tool that runs a script calling the others, so a request would name
#: the script and not the command. Denied, it is not offered and every tool is called directly.
CODE_MODE = {"execute": "deny"}


def permission_rules(
    permission_mode: str,
    kind: str | None = None,
    *,
    meta_dir: Path | None = None,
    cwd: Path | None = None,
    read_roots: tuple[Path, ...] = (),
    own_roots: tuple[Path, ...] = (),
    denied_roots: tuple[Path, ...] = (),
    no_tools: bool = False,
    restricted: bool = False,
) -> dict[str, Any]:
    """The ``permission`` object for one chassis permission mode and session kind."""
    if no_tools:
        return {"*": "deny"}
    if permission_mode == PLAN_MODE:
        # Plan-like: deny everything that is not a read or a search.
        return {"*": "deny", "read": "allow", "grep": "allow", "glob": "allow"}
    if permission_mode == "auto":
        rules: dict[str, Any] = {**dict.fromkeys(ASK_ACTIONS, "allow"), **CODE_MODE}
        if kind == WORKER:
            rules["edit"] = _worker_edit_rules(meta_dir, cwd, denied_roots, restricted)
        elif kind == REASONING:
            rules["edit"] = _edit_rules(meta_dir, cwd, denied_roots)
        rules["external_directory"] = "allow"
        return rules
    rules = {**dict.fromkeys(ASK_ACTIONS, "ask"), **CODE_MODE}
    if kind == REASONING:
        rules["edit"] = _edit_rules(meta_dir, cwd, denied_roots)
        if read_roots:
            rules["external_directory"] = _external_directory_rules(read_roots)
    elif kind == WORKER:
        rules["edit"] = _worker_edit_rules(meta_dir, cwd, denied_roots, restricted)
        if own_roots:
            rules["external_directory"] = _external_directory_rules(own_roots)
    return rules


def _edit_rules(
    meta_dir: Path | None, cwd: Path | None, denied: tuple[Path, ...] = ()
) -> dict[str, str]:
    """Edits: allowed under the project's meta dir; memory stays denied.

    OpenCode checks its ``edit`` rules on the file's ``resource``, the path relative to the
    project, so a root inside ``cwd`` gets its relative pattern too. The rules use
    ``/`` on every system.
    """
    # OpenCode on Windows: whether it matches these absolute `/` rules is not verified.
    rules: dict[str, str] = {"*": "ask"}
    if meta_dir is not None:
        _allow_root(rules, meta_dir, cwd)
    _deny_outside_rules(rules, denied)
    _deny_memory_rules(rules, meta_dir, cwd)
    _deny_links(rules, _targets(meta_dir, denied), cwd)
    return rules


def _worker_edit_rules(
    meta_dir: Path | None,
    cwd: Path | None,
    denied: tuple[Path, ...] = (),
    restricted: bool = False,
) -> dict[str, str]:
    """A worker edits its workplace freely in a Trusted project, asks in a Restricted one; memory
    and context stay denied."""
    rules: dict[str, str] = {"*": "ask" if restricted else "allow"}
    _deny_outside_rules(rules, denied)
    _deny_memory_rules(rules, meta_dir, cwd)
    _deny_links(rules, _targets(meta_dir, denied), cwd)
    return rules


def _deny_outside_rules(rules: dict[str, str], denied: tuple[Path, ...]) -> None:
    """The user's memory and the other chassis projects are never edited from here.

    OpenCode names a file outside the project by its absolute path, links not followed: the path
    as written and the real one are both denied.
    """
    for root in denied:
        for path in (root, Path(os.path.realpath(root))):
            rules[f"{path.as_posix()}/**"] = "deny"


def _targets(meta_dir: Path | None, denied: tuple[Path, ...]) -> tuple[Path, ...]:
    own = () if meta_dir is None else (meta_dir / "context", meta_dir / "memory")
    return (*own, *denied)


def _deny_links(rules: dict[str, str], targets: tuple[Path, ...], cwd: Path | None) -> None:
    """OpenCode checks the path as written: a link of the project to a denied folder is denied."""
    if cwd is None:
        return
    for link in links_into(cwd, targets):
        for name in (link.as_posix(), link.relative_to(cwd).as_posix()):
            rules[name] = "deny"
            rules[f"{name}/**"] = "deny"


def _deny_memory_rules(rules: dict[str, str], meta_dir: Path | None, cwd: Path | None) -> None:
    """Memory and context go through the memory tools: last, so OpenCode's last match wins."""
    if meta_dir is None:
        return
    for part in ("context", "memory"):
        root = meta_dir / part
        rules[f"{root.as_posix()}/**"] = "deny"
        relative = _relative(root, cwd)
        if relative:
            rules[f"{relative}/**"] = "deny"


def _allow_root(rules: dict[str, str], root: Path, cwd: Path | None) -> None:
    if any(char in root.as_posix() for char in "*?"):
        return  # in a rule they match other folders too: the edits ask
    rules[f"{root.as_posix()}/**"] = "allow"
    relative = _relative(root, cwd)
    if relative:
        rules[f"{relative}/**"] = "allow"


def _relative(root: Path, cwd: Path | None) -> str | None:
    """*root* as a project-relative posix path, when it is inside *cwd*."""
    if cwd is None:
        return None
    try:
        relative = root.relative_to(cwd)
    except ValueError:
        return None
    return relative.as_posix() if relative.parts else None


def _external_directory_rules(read_roots: tuple[Path, ...]) -> dict[str, str]:
    """Reading the project's worktrees is the orchestrator's job: no card."""
    rules: dict[str, str] = {"*": "ask"}
    for root in read_roots:
        if not any(char in str(root) for char in "*?"):
            rules[f"{root}/**"] = "allow"
    return rules


def config_content(
    permission_mode: str,
    inherited: str | None = None,
    *,
    kind: str | None = None,
    meta_dir: Path | None = None,
    cwd: Path | None = None,
    read_roots: tuple[Path, ...] = (),
    own_roots: tuple[Path, ...] = (),
    denied_roots: tuple[Path, ...] = (),
    disabled_mcp: tuple[str, ...] = (),
    no_tools: bool = False,
    restricted: bool = False,
) -> str:
    """The ``OPENCODE_CONFIG_CONTENT`` JSON: our rules over the inherited value."""
    document = _document(inherited)
    base = _permission(document.get("permission"))
    rules = permission_rules(
        permission_mode,
        kind,
        meta_dir=meta_dir,
        cwd=cwd,
        read_roots=read_roots,
        own_roots=own_roots,
        denied_roots=denied_roots,
        no_tools=no_tools,
        restricted=restricted,
    )
    if isinstance(base.get("edit"), dict) and isinstance(rules.get("edit"), dict):
        rules = {**rules, "edit": {**base["edit"], **rules["edit"]}}
    document["permission"] = {**base, **rules}
    if disabled_mcp:
        off = {name: dict(OFF) for name in disabled_mcp}
        document["mcp"] = {**_mapping(document.get("mcp")), **off}
    return json.dumps(document, ensure_ascii=False)


def _document(inherited: str | None) -> dict[str, Any]:
    if not inherited:
        return {}
    try:
        parsed = json.loads(inherited)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _permission(inherited: Any) -> dict[str, Any]:
    if isinstance(inherited, dict):
        return dict(inherited)
    if isinstance(inherited, str):
        # ``"permission": "allow"`` means a catch-all rule; our keys still override it.
        return {"*": inherited}
    return {}
