"""First run: the user's language and (optionally) a git remote for the user memory."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from ..core import tomlfile, userdirs
from ..core.gitutil import GitFailed
from ..memory import sync
from ..memory.usermem import UserMemory

CONFIG_FILE = "config.toml"
LANGUAGE_NAMES = {"en": "English", "it": "Italiano"}


def config_path() -> Path:
    return userdirs.config_dir() / CONFIG_FILE


def needed() -> bool:
    return userdirs.configured_language() is None


def set_language(language: str) -> None:
    tomlfile.update(config_path().parent, config_path(), {"user": {"language": language}})


def set_remote(remote: str, push: str | None = None) -> None:
    """Save the user-memory remote in ``config.toml`` and on the repo, when it exists."""
    patch = {"memory": {"remote": remote.strip()}}
    if push in userdirs.PUSH_MODES:
        patch["memory"]["push"] = push
    tomlfile.update(config_path().parent, config_path(), patch)
    memory = UserMemory.default()
    if (memory.directory / ".git").exists():
        sync.set_remote(memory.directory, remote.strip())


def run(ask: Callable[[str], str] = input, interactive: bool | None = None) -> bool:
    """Ask once; True when it ran. Without a terminal nothing is asked or written."""
    tty = sys.stdin.isatty() if interactive is None else interactive
    if not tty or not needed():
        return False
    guess = userdirs.user_language()
    question = f"Language for chassis, en or it [{guess}]: "
    answer = ask(question).strip().lower()
    language = answer if answer in LANGUAGE_NAMES else guess
    remote = ask(
        "Git remote to back up your user memory (optional; it stays only on this machine "
        "until you set one) [Enter to skip]: "
    ).strip()
    set_language(language)
    memory = UserMemory.default()
    try:
        memory.ensure()
    except GitFailed as exc:
        print(f"chassis: user memory not ready: {exc}", file=sys.stderr)
    set_remote(remote)
    return True
