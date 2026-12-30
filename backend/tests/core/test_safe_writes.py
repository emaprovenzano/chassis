"""Every write, move and delete goes through ``core/safefs``.

The repo's content is not trusted: nothing under a project is written, moved or deleted outside
it, and the only module that calls the filesystem's write APIs is ``core/safefs`` (with
``core/atomic``, its rename helper). This test walks the AST of every module under
``src/chassis`` and fails on those calls elsewhere.

``ALLOWED`` names the modules that write only under chassis's own folders (state, config, cache,
the user's export path), never under a project. **A module that writes under a project must not be
added to ALLOWED**: it moves to ``safefs`` instead.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "chassis"

#: Modules that may call the write APIs directly: safefs itself and the rename helper it uses.
EXEMPT = frozenset({"core.safefs", "core.atomic"})

#: ``module -> why it may write directly``; each one writes only under a folder chassis owns.
ALLOWED: dict[str, str] = {
    "__main__": "the missing standard streams when started without a console",
    "appwindow": "the desktop window's storage folder",
    "attachments.repository": "attachment drafts and session copies in the state folder",
    "attachments.service": "the upload temp file and session copies in the state folder",
    "launchers": "the desktop launcher entry, shortcuts, the app bundle and their icons",
    "window": "the window's server file",
    "commands.launcher": "the launcher's log file",
    "connections.keyring_store": "the plain-file keyring fallback in the config folder",
    "connections.models_snapshot": "the saved model listings in the config folder",
    "connections.repository": "connections.toml in the config folder",
    "core.auth": "the one-time login tokens in the config folder",
    "core.filelock": "the lock files in the state folder",
    "engines.settingsfile": "an agent's settings, copied to the data folder",
    "engines.updates": "the updates downloaded to the data folder",
    "external.sessions": "the hidden-sessions index in the state folder",
    "extraction.cursors": "the extraction cursors in the state folder",
    "extraction.service": "the extraction state in the state folder",
    "gather.plan": "gather's plan and drafts in the state folder",
    "gather.service": "gather's state files in the state folder",
    "memory.backup": "the memory backup work folder and the user's export path",
    "memory.backup_router": "the memory backup work folder",
    "memory.usermem": "the user's own memory repo in the config folder",
    "projects.repository": "the project registry in the config folder",
    "runs.registry": "the run records in the state folder",
    "sessions.runlog": "a run's log in the state folder",
    "channels.events": "the channel state in the state folder",
    "channels.gates": "the channel state in the state folder",
    "usage.store": "the usage counters in the state folder",
}

#: ``os``/``shutil``/``tempfile`` functions that write, move or delete.
FUNCTIONS = frozenset(
    {
        "os.replace",
        "os.rename",
        "os.open",
        "os.unlink",
        "os.remove",
        "shutil.move",
        "shutil.copy",
        "shutil.copy2",
        "shutil.copyfile",
        "shutil.copytree",
        "shutil.rmtree",
        "tempfile.mkstemp",
    }
)

#: Path methods that write, move or delete.
METHODS = frozenset({"write_text", "write_bytes", "unlink", "rmdir", "symlink_to", "touch"})

#: Modes that write; a read-only ``open`` is not a write.
WRITE_CHARS = frozenset("wax+")


#: Method calls that are not filesystem writes, by module and method: chassis's own methods.
NOT_FILES: dict[tuple[str, str], str] = {
    ("sessions.session", "touch"): "Session.touch, the idle clock",
    ("sessions.manager", "touch"): "Session.touch, the idle clock",
    ("channels.delivery", "touch"): "ChannelStore.touch, message counters",
    ("core.security", "touch"): "SessionStore.touch, the session's last use",
}


def _module_of(path: Path) -> str:
    parts = list(path.relative_to(PACKAGE).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _dotted(node: ast.expr) -> str | None:
    """``os.replace`` for an attribute chain on a plain name; ``None`` for anything else."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _mode_writes(mode: ast.expr | None) -> bool:
    return (
        isinstance(mode, ast.Constant)
        and isinstance(mode.value, str)
        and any(char in mode.value for char in WRITE_CHARS)
    )


def _mode_arg(call: ast.Call, position: int) -> ast.expr | None:
    if len(call.args) > position:
        return call.args[position]
    for keyword in call.keywords:
        if keyword.arg == "mode":
            return keyword.value
    return None


def _offenders(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    module = _module_of(path)
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        if name is not None and name.split(".", 1)[0] == "safefs":
            continue  # the allowed API itself
        if isinstance(node.func, ast.Name) and node.func.id == "open":
            if _mode_writes(_mode_arg(node, 1)):
                found.append(f"{module}:{node.lineno}: open() writes")
        elif name in FUNCTIONS:
            found.append(f"{module}:{node.lineno}: {name}")
        elif isinstance(node.func, ast.Attribute):
            if node.func.attr in METHODS:
                if (module, node.func.attr) not in NOT_FILES:
                    found.append(f"{module}:{node.lineno}: .{node.func.attr}()")
            elif node.func.attr == "open" and _mode_writes(_mode_arg(node, 0)):
                found.append(f"{module}:{node.lineno}: .open() writes")
            elif node.func.attr in {"rename", "replace"} and len(node.args) == 1:
                found.append(f"{module}:{node.lineno}: .{node.func.attr}(one argument)")
    return found


def test_writes_move_and_delete_only_through_safefs() -> None:
    found = [
        line
        for path in sorted(PACKAGE.rglob("*.py"))
        if _module_of(path) not in EXEMPT | set(ALLOWED)
        for line in _offenders(path)
    ]
    assert not found, (
        "write, move or delete outside core/safefs (move the call to safefs, or explain under "
        "which folder chassis owns in ALLOWED):\n" + "\n".join(found)
    )
