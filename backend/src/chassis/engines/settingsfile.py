"""Per-session flag settings for Claude Code (``--settings <file>``).

A profile that points Claude Code at another endpoint (DeepSeek, GLM, MiMo, Kimi, a custom one)
must not be hijacked by the user's ``~/.claude/settings.json``: its ``env`` block outranks the
process environment but **not** the command line, and the command line outranks every file
(https://code.claude.com/docs/en/settings#settings-precedence). So each isolated session gets a
small JSON file whose ``env`` carries the profile's values and blanks the competing variables; the
SDK passes it as ``settings``, which becomes ``--settings`` on the CLI.

For a connection whose key is in the OS keyring the file holds no key at all: its
``apiKeyHelper`` names the chassis command that prints the key, and the key stays in the keyring.
A profile that still hands its token over in ``env`` (the old ``secrets`` map) writes the resolved
token, so the file is 0600 inside the chassis state dir, one per session, deleted when the session
closes; the path may appear in argv, the token never does.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
from pathlib import Path
from typing import Any

from ..core import logs

DIR_MODE = 0o700
FILE_MODE = 0o600

#: Environment variables that can route a Claude Code session away from the profile: the ones a
#: user settings file or a shell profile may set. For an isolated profile they are blanked in the
#: session's flag settings (an empty value counts as unset for endpoint selection).
COMPETING_ENV: tuple[str, ...] = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "ANTHROPIC_DEFAULT_FABLE_MODEL",
    "ANTHROPIC_SMALL_FAST_MODEL",
    "ANTHROPIC_CUSTOM_HEADERS",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "AWS_BEARER_TOKEN_BEDROCK",
    "ANTHROPIC_AWS_API_KEY",
    "ANTHROPIC_AWS_BASE_URL",
    "ANTHROPIC_AWS_WORKSPACE_ID",
    "ANTHROPIC_VERTEX_PROJECT_ID",
    "ANTHROPIC_VERTEX_BASE_URL",
    "ANTHROPIC_FOUNDRY_API_KEY",
    "ANTHROPIC_FOUNDRY_AUTH_TOKEN",
    "ANTHROPIC_FOUNDRY_BASE_URL",
    "ANTHROPIC_FOUNDRY_RESOURCE",
)


def flag_settings_env(profile_env: dict[str, str], secret_values: dict[str, str]) -> dict[str, str]:
    """The ``env`` block of the session's flag settings: profile values over blanked rivals."""
    env = dict.fromkeys(COMPETING_ENV, "")
    env.update(profile_env)
    env.update(secret_values)
    return env


def disabled_mcp_settings(names: tuple[str, ...]) -> dict[str, list[str]]:
    """``disabledMcpjsonServers``: the servers of the project's ``.mcp.json`` to reject.

    Documented in Claude Code's settings reference ("Reject specific servers from a project's
    .mcp.json", any settings file); on the command line it outranks the project files.
    """
    return {"disabledMcpjsonServers": list(names)} if names else {}


def write_flag_settings(
    env: dict[str, str],
    directory: Path,
    *,
    name: str | None = None,
    api_key_helper: str | None = None,
    disabled_mcp: tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write one session's flag settings and return its path (0600, in a 0700 folder).

    ``api_key_helper`` is the command Claude Code runs to get the credential: the file
    carries the command, never the key. A connection whose key is in the keyring gets one; a profile
    that hands its token over in ``env`` (the old ``secrets`` map) does not.
    """
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):  # a folder we cannot chmod is still usable
        folder.chmod(DIR_MODE)
    filename = f"settings-{name or secrets.token_hex(6)}.json"
    target = folder / filename
    document = {
        "env": dict(env),
        "apiKeyHelper": api_key_helper or "",
        **disabled_mcp_settings(disabled_mcp),
        **(extra or {}),
    }
    body = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    tmp = target.with_name(target.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    logs.event(
        "claude",
        "settings.file",
        level=logs.AI_SUPP,
        path=str(target),
        keys=len(env),
    )
    return target


def cleanup_flag_settings(directory: Path) -> int:
    """Delete every leftover flag settings file at server start; returns how many.

    A killed server leaves the files (and their tokens) behind; a restored session writes a new
    one, so old ones are never needed.
    """
    folder = Path(directory)
    removed = 0
    try:
        entries = list(folder.iterdir())
    except OSError:
        return 0
    for entry in entries:
        name = entry.name
        if not (name.startswith("settings-") and (name.endswith(".json") or name.endswith(".tmp"))):
            continue
        try:
            entry.unlink()
            removed += 1
        except OSError:  # pragma: no cover - best effort
            continue
    if removed:
        logs.event("claude", "settings.cleanup", removed=removed, dir=str(folder))
    return removed


def remove_flag_settings(path: Path | None) -> None:
    """Delete a flag settings file; never raises."""
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:  # pragma: no cover - best effort
        logs.event("claude", "settings.remove_failed", level=logging.WARNING, path=str(path))
