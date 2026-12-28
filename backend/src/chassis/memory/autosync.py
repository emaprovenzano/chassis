"""Background memory sync: ``push = "auto"`` and the check at server start.

A memory commit schedules a push of its repo two minutes later (every new commit restarts the
wait); the push never blocks a write and its failure is kept for the sync bar. At server start a
repo with a remote is fetched once and rebased when behind.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from ..core import tomlfile, userdirs
from . import backup, repository, sync

DEBOUNCE_S = 120.0


class AutoPush:
    """One debounced push per repo."""

    def __init__(self, delay: float = DEBOUNCE_S) -> None:
        self.delay = delay
        self._timers: dict[str, threading.Timer] = {}
        self._lock = threading.Lock()

    def schedule(
        self,
        directory: Path,
        lock_path: Path | None = None,
        remote: str = sync.REMOTE,
        branch: str | None = None,
    ) -> None:
        key = f"{Path(directory).resolve()}@{remote}"
        timer = threading.Timer(
            self.delay, self._run, args=(directory, lock_path, key, remote, branch)
        )
        timer.daemon = True
        with self._lock:
            old = self._timers.pop(key, None)
            if old is not None:
                old.cancel()
            self._timers[key] = timer
        timer.start()

    def pending(self) -> int:
        with self._lock:
            return len(self._timers)

    def cancel_all(self) -> None:
        with self._lock:
            timers, self._timers = list(self._timers.values()), {}
        for timer in timers:
            timer.cancel()

    def _run(
        self,
        directory: Path,
        lock_path: Path | None,
        key: str,
        remote: str,
        branch: str | None,
    ) -> None:
        with self._lock:
            self._timers.pop(key, None)
        result = sync.push(directory, lock_path, remote, branch)
        sync.note(directory, remote, auto_error=None if result["ok"] else result["error"])
        if result["ok"] and branch is not None:
            backup.record_push(userdirs.state_dir(), branch)


AUTO = AutoPush()


def install(config_file: Path, auto: AutoPush | None = None) -> None:
    """Make memory commits schedule a push when ``[memory] push = "auto"`` and a remote (or the
    backup repository) is set."""
    pusher = auto or AUTO

    def after_commit(store: Any) -> None:
        prefs = userdirs.memory_settings(tomlfile.read(config_file))
        if prefs["push"] != "auto":
            return
        if sync.remote_url(store.meta_dir):
            pusher.schedule(store.meta_dir, store.lock_path)
        branch = backup.branch_of(store.scope, store.meta_dir)
        if prefs["backup"] and branch is not None:
            sync.set_remote(store.meta_dir, prefs["backup"], backup.BACKUP_REMOTE)
            pusher.schedule(store.meta_dir, store.lock_path, backup.BACKUP_REMOTE, branch)

    repository.commit_listener = after_commit


def schedule_missing(
    directory: Path,
    lock_path: Path | None,
    url: str,
    branch: str,
    auto: AutoPush | None = None,
) -> None:
    """Schedule a push when the backup at *url* has no *branch* yet.

    A project added or repaired with a memory of its own commits nothing, so no memory write asks
    for its branch. A backup that cannot be listed is left alone: a push keeps its error in the
    sync bar when one is asked for.
    """
    try:
        branches = {row["branch"] for row in backup.list_backups(url)}
    except backup.BackupError:
        logging.getLogger(__name__).warning("%s: backup not listed, no push scheduled", branch)
        return
    if branch in branches:
        return
    sync.set_remote(directory, url, backup.BACKUP_REMOTE)
    (auto or AUTO).schedule(directory, lock_path, backup.BACKUP_REMOTE, branch)


def start_check(directory: Path, lock_path: Path | None = None) -> threading.Thread | None:
    """At server start: fetch and rebase when behind, in the background; one thread per repo."""
    if not sync.remote_url(directory):
        return None
    thread = threading.Thread(target=sync.integrate, args=(directory, lock_path), daemon=True)
    thread.start()
    return thread


def start_user_memory_checks(user: Any, config_dir: Path | None) -> None:
    """At server start: the user memory's outside edits, remote check and ``push = "auto"``."""
    if config_dir is not None:
        install(config_dir / userdirs.CONFIG_FILE)
    if not user.exists():
        return
    try:
        user.store.capture_external()
    except Exception:  # never stop the server for a memory check
        logging.getLogger(__name__).exception("user memory check at start failed")
    start_check(user.directory, user.store.lock_path)
