"""What agents read: .mcp.json, opencode.json, Claude settings, CLAUDE.md blocks."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

from ..core import jsonedit, userdirs
from ..core.pathutil import claude_absolute
from ..memory.startblock import TOOLS_RULE
from ..tools.registry import STDIO_SERVER_NAME
from .meta import INSTRUCTIONS_FILE
from .plan import InitPlan, Step, _Clash, _read, _rel, _step, _write

SERVER_NAME = STDIO_SERVER_NAME


OPENCODE_SCHEMA = "https://opencode.ai/config.json"


_MCP_JSON_SERVER = {"type": "stdio", "command": "chassis", "args": ["mem", "mcp"]}
#: The entry ``chassis init`` wrote in older versions (the ``mem-mcp`` alias): replaced on sight.
_OLD_MCP_JSON_SERVER = {"type": "stdio", "command": "chassis", "args": ["mem-mcp"]}
#: ``CHASSIS_HARNESS`` is what ``chassis mem mcp`` writes in the ``Chassis-Source`` of its commits.
MCP_JSON_SERVER = {**_MCP_JSON_SERVER, "env": {"CHASSIS_HARNESS": "claude-code"}}


_OPENCODE_SERVER = {"type": "local", "command": ["chassis", "mem", "mcp"], "enabled": True}
_OLD_OPENCODE_SERVER = {"type": "local", "command": ["chassis", "mem-mcp"], "enabled": True}
OPENCODE_SERVER = {**_OPENCODE_SERVER, "environment": {"CHASSIS_HARNESS": "opencode"}}


BLOCK_BEGIN = "<!-- chassis:begin -->"


BLOCK_END = "<!-- chassis:end -->"


BLOCK_RE = re.compile(rf"\n?{re.escape(BLOCK_BEGIN)}.*?{re.escape(BLOCK_END)}\n?", re.S)


def _json_file(
    plan: InitPlan,
    apply: bool,
    name: str,
    edits: list[Callable[[str], str]],
    fresh: str,
    what: str = SERVER_NAME,
) -> None:
    """Merge *edits* into ``<root>/name``; create it from *fresh* when missing or empty."""
    path = plan.root / name
    text = _read(path, plan.root)
    if text is None or not text.strip():
        _step(plan, apply, Step("create", path), lambda: _write(plan.root, path, fresh))
        return
    try:
        merged = text
        for edit in edits:
            merged = edit(merged)
    except _Clash:
        plan.steps.append(Step("edited", path, f"{what} differs from the default"))
        return
    except jsonedit.JsonEditError as exc:
        plan.steps.append(Step("edited", path, f"not plain JSON ({exc}); add {what} by hand"))
        return
    if merged == text:
        plan.steps.append(Step("keep", path))
    else:
        _step(plan, apply, Step("add", path, what), lambda: _write(plan.root, path, merged))


def _server_clash(key: list[str], want: object, *older: object) -> Callable[[str], str]:
    """Set the server entry; an entry that is neither *want* nor an *older* default is a clash."""

    def edit(text: str) -> str:
        found = jsonedit.get(text, key)
        if found is not None and found != want and found not in older:
            raise _Clash
        if found is not None and found != want:  # an older default: replace it
            text = jsonedit.remove_member(text, key)
        return jsonedit.set_member(text, key, want)

    return edit


def _mcp_json(plan: InitPlan, apply: bool) -> None:
    key = ["mcpServers", SERVER_NAME]
    fresh = json.dumps({"mcpServers": {SERVER_NAME: MCP_JSON_SERVER}}, indent=2) + "\n"
    _json_file(
        plan, apply, ".mcp.json", [_server_clash(key, MCP_JSON_SERVER, _OLD_MCP_JSON_SERVER)], fresh
    )


def _instructions_path(plan: InitPlan) -> str:
    return os.path.relpath(plan.meta / "memory" / "MEMORY.md", plan.root).replace(os.sep, "/")


def _opencode_entries(plan: InitPlan) -> list[str]:
    """What OpenCode loads: OpenCode is not known to expand ``~``, so user files are absolute."""
    user = userdirs.user_memory_dir().as_posix()
    return [
        INSTRUCTIONS_FILE,
        f"{user}/profile.md",
        f"{user}/preferences.md",
        _rel_to_root(plan, plan.meta / "memory" / "project.md"),
        _rel_to_root(plan, plan.meta / "context" / "conventions.md"),
        _instructions_path(plan),
    ]


def _drop_stale_user_entries(text: str, wanted: list[str]) -> str:
    """Old user-memory paths (the config folder moved) are replaced."""
    current = jsonedit.get(text, ["instructions"])
    for entry in current if isinstance(current, list) else []:
        stale = (
            isinstance(entry, str)
            and entry not in wanted
            and re.search(r"/chassis/memory/(profile|preferences)\.md$", entry)
        )
        if stale:
            text = jsonedit.remove_element(text, ["instructions"], entry)
    return text


def _home_form_of_memory() -> str | None:
    """``~/<relative>`` of the user memory when it is the default folder under the home."""
    default = userdirs.real_locations()["config dir"] / "memory"
    if userdirs.user_memory_dir() != default:
        return None
    try:
        return f"~/{default.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return None


def _memory_rule_path() -> str:
    return _home_form_of_memory() or claude_absolute(userdirs.user_memory_dir())


def claude_deny_rules() -> list[str]:
    """Claude Code deny rules for the user memory: ``~`` form for the default config folder.

    Only ``Edit``: Claude Code checks file permissions against ``Edit(path)`` and ``Read(path)``
    rules, and an ``Edit`` rule covers every file-modifying tool; a ``Write(path)`` rule is
    accepted but never matches (https://code.claude.com/docs/en/permissions, section
    "Write(path), NotebookEdit(path), and Glob(path) rules never match").
    """
    return [f"Edit({_memory_rule_path()}/**)"]


def opencode_deny_pattern() -> str:
    return f"{userdirs.user_memory_dir().as_posix()}/**"


def _drop_stale_deny(text: str, wanted: list[str]) -> str:
    current = jsonedit.get(text, ["permissions", "deny"])
    for rule in current if isinstance(current, list) else []:
        stale = (
            isinstance(rule, str)
            and rule not in wanted
            and re.fullmatch(r"Edit\(.*/chassis/memory/\*\*\)", rule)
        )
        if stale:
            text = jsonedit.remove_element(text, ["permissions", "deny"], rule)
    return text


AUTO_MEMORY_KEY = "autoMemoryEnabled"


def _claude_settings(plan: InitPlan, apply: bool) -> None:
    """``.claude/settings.json``: the file tools may not write the user's memory, and Claude's
    own auto memory is off (the chassis memory is the only one)."""
    rules = claude_deny_rules()

    def add(text: str) -> str:
        text = _drop_stale_deny(text, rules)
        for rule in rules:
            text = jsonedit.append_element(text, ["permissions", "deny"], rule)
        return text

    def auto_memory_off(text: str) -> str:
        if jsonedit.get(text, [AUTO_MEMORY_KEY]) not in (None, False):
            text = jsonedit.remove_member(text, [AUTO_MEMORY_KEY])
        return jsonedit.set_member(text, [AUTO_MEMORY_KEY], False)

    fresh = json.dumps({"permissions": {"deny": rules}, AUTO_MEMORY_KEY: False}, indent=2) + "\n"
    _json_file(
        plan, apply, ".claude/settings.json", [add, auto_memory_off], fresh,
        "user-memory deny rules, auto memory off",
    )  # fmt: skip


def _opencode_permission(text: str) -> str:
    """Deny ``edit`` on the user memory; an existing non-object ``permission`` is left alone."""
    for path in (["permission"], ["permission", "edit"]):
        found = jsonedit.get(text, path)
        if found is not None and not isinstance(found, dict):
            return text
    return jsonedit.set_member(text, ["permission", "edit", opencode_deny_pattern()], "deny")


def _opencode_json(plan: InitPlan, apply: bool) -> None:
    key = ["mcp", SERVER_NAME]
    entries = _opencode_entries(plan)

    def add_entries(text: str) -> str:
        text = _drop_stale_user_entries(text, entries)
        for entry in entries:
            text = jsonedit.append_element(text, ["instructions"], entry)
        return text

    edits = [
        _server_clash(key, OPENCODE_SERVER, _OLD_OPENCODE_SERVER),
        add_entries,
        _opencode_permission,
    ]
    fresh = (
        json.dumps(
            {
                "$schema": OPENCODE_SCHEMA,
                "mcp": {SERVER_NAME: OPENCODE_SERVER},
                "instructions": entries,
                "permission": {"edit": {opencode_deny_pattern(): "deny"}},
            },
            indent=2,
        )  # fmt: skip
        + "\n"
    )
    _json_file(plan, apply, "opencode.json", edits, fresh)


def _rel_to_root(plan: InitPlan, target: Path) -> str:
    return os.path.relpath(target, plan.root).replace(os.sep, "/")


def _already_references(text: str, memory: str, imports: bool) -> bool:
    """Whether *text* (outside the block) already imports or points to *memory*."""
    if not imports:
        return memory in text
    return re.search(rf"(?:^|\s)@(?:\./)?{re.escape(memory)}(?=\s|$)", text) is not None


def _user_import_dir() -> str:
    """``~/.config/chassis/memory`` (Windows: ``~/AppData/...``) unless the config folder is
    elsewhere (XDG); then the absolute path, with forward slashes."""
    return _home_form_of_memory() or userdirs.user_memory_dir().as_posix()


def _import_paths(plan: InitPlan, conventions: bool = True) -> list[str]:
    """What the block loads, in order: chassis rules, user profile and preferences, the project
    vision and its conventions (``conventions=False`` is the block of before)."""
    user = _user_import_dir()
    memory = plan.meta / "memory"
    return [
        INSTRUCTIONS_FILE,
        f"{user}/profile.md",
        f"{user}/preferences.md",
        _rel_to_root(plan, memory / "project.md"),
        *([_rel_to_root(plan, plan.meta / "context" / "conventions.md")] if conventions else []),
        _instructions_path(plan),
    ]


#: What each memory file is, in the order of :func:`_import_paths` (the AGENTS.md index).
MEMORY_FILE_NOTES = (
    "chassis rules",
    "who the user is",
    "how the user likes to work",
    "what this project is for (its vision)",
    "the project's conventions",
    "index of the project memory",
)


def _notes(conventions: bool) -> tuple[str, ...]:
    return (
        MEMORY_FILE_NOTES
        if conventions
        else tuple(n for n in MEMORY_FILE_NOTES if n != "the project's conventions")
    )


def tools_rule(rule: bool) -> str:
    """The tools-or-CLI line of the block; empty for a block of an earlier format."""
    return f"{TOOLS_RULE}\n" if rule else ""


def _block_text(
    plan: InitPlan, imports: bool, outside: str = "", rule: bool = True, conventions: bool = True
) -> tuple[str, bool]:
    """The block, and whether it left out something the file already imports.

    CLAUDE.md imports the files. AGENTS.md lists them with what each holds and says who reads
    them when: the orchestrator at the start, a worker only if its task needs it.
    """
    if imports:
        return _block_text_v2(plan, imports, outside, rule, conventions)
    paths = _import_paths(plan, conventions)
    notes = dict(zip(paths, _notes(conventions), strict=True))
    todo = [p for p in paths if not _already_references(outside, p, imports)]
    meta_rel = _rel(plan.meta, plan.root)
    index = "".join(f"- `{p}`: {notes[p]}\n" for p in todo)
    return (
        f"{BLOCK_BEGIN}\n## Project memory (chassis)\nMemory files:\n{index}\n"
        "The lead reads the memory at the start of a session; a worker reads a file "
        "only when its task needs it.\n"
        f"Project memory lives in `{meta_rel}/memory/`. Write it only through the `{SERVER_NAME}` "
        "tools (`mem_append`, `mem_str_replace`, `mem_write`); never edit those files directly.\n"
        f"{tools_rule(rule)}{BLOCK_END}\n"
    ), len(todo) < len(paths)


def _block_text_v2(
    plan: InitPlan, imports: bool, outside: str = "", rule: bool = True, conventions: bool = True
) -> tuple[str, bool]:
    """The older block: ``@`` imports, or "Read ... first" lines; later it ends with the
    tools-or-CLI rule (``rule=False`` is the text before, kept to recognise it)."""
    paths = _import_paths(plan, conventions)
    todo = [p for p in paths if not _already_references(outside, p, imports)]
    meta_rel = _rel(plan.meta, plan.root)
    pointers = "".join(f"@{p}\n" if imports else f"Read `{p}` first.\n" for p in todo)
    return (
        f"{BLOCK_BEGIN}\n## Project memory (chassis)\n{pointers}\n"
        f"Project memory lives in `{meta_rel}/memory/`. Write it only through the `{SERVER_NAME}` "
        "tools (`mem_append`, `mem_str_replace`, `mem_write`); never edit those files directly.\n"
        f"{tools_rule(rule)}{BLOCK_END}\n"
    ), len(todo) < len(paths)


def _block_text_v1(plan: InitPlan, imports: bool, referenced: bool) -> str:
    """The block of the first format (the memory index only), to recognise and upgrade it."""
    memory = _instructions_path(plan)
    meta_rel = _rel(plan.meta, plan.root)
    pointer = "" if referenced else (f"@{memory}\n" if imports else f"Read `{memory}` first.\n")
    return (
        f"{BLOCK_BEGIN}\n## Project memory (chassis)\n{pointer}\n"
        f"Project memory lives in `{meta_rel}/memory/`. Write it only through the `{SERVER_NAME}` "
        "tools (`mem_append`, `mem_str_replace`, `mem_write`); never edit those files directly.\n"
        f"{BLOCK_END}\n"
    )


def _markdown_block(plan: InitPlan, apply: bool, name: str, imports: bool) -> None:
    path = plan.root / name
    text = _read(path, plan.root)
    if text is None or not text.strip():
        block, _ = _block_text(plan, imports)
        _step(
            plan,
            apply,
            Step("create", path, "chassis block"),
            lambda: _write(plan.root, path, block),
        )
        return
    found = BLOCK_RE.search(text)
    outside = BLOCK_RE.sub("", text, count=1) if found else text
    block, skipped = _block_text(plan, imports, outside)
    if found:
        current = found.group(0).strip()
        if current == block.strip():
            plan.steps.append(Step("keep", path))
            return
        index = _instructions_path(plan)
        known = {
            _block_text(plan, imports, outside, rule=False)[0].strip(),
            _block_text_v2(plan, imports, outside, rule=False)[0].strip(),
            _block_text_v1(plan, imports, _already_references(outside, index, imports)).strip(),
            _block_text_v2(plan, imports, outside)[0].strip(),
        }  # fmt: skip
        # the blocks of before the conventions file: the same formats without that line
        known |= {
            fn(plan, imports, outside, rule=r, conventions=False)[0].strip()
            for fn in (_block_text, _block_text_v2)
            for r in (True, False)
        }
        # the blocks of before the role was called "lead"
        known |= {
            block_.replace("The lead reads", "The orchestrator reads")
            for block_ in known | {block.strip()}
        }
        if current in known:  # a block of an earlier format or layout: bring it up to date
            new = text.replace(current, block.strip(), 1)
            note = "chassis block updated"
            _step(plan, apply, Step("add", path, note), lambda: _write(plan.root, path, new))
        else:
            plan.steps.append(Step("edited", path, "block changed"))
        return
    lead = "\n" if text.endswith("\n") else "\n\n"
    note = "chassis block; import already present" if skipped else "chassis block"
    _step(
        plan, apply, Step("add", path, note), lambda: _write(plan.root, path, text + lead + block)
    )


def _strip_block(text: str) -> str | None:
    new = BLOCK_RE.sub("", text, count=1)
    return None if not new.strip() else new
