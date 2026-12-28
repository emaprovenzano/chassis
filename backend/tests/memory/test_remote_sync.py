"""Auto push after commits, and a second clone that is behind or diverged."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from chassis.core import userdirs
from chassis.memory import autosync, backup, repository, sync
from chassis.memory.repository import MemoryStore

PROFILE = "- Works on Linux [stated]\n"
OTHER = "- Other file [stated]\n"


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def make_clone(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@t")
    git(path, "config", "user.name", "t")
    (path / "chassis.toml").write_text(
        f'name = "{path.name}"\n\n[project]\nid = "test-sync-{path.name}"\n',
        encoding="utf-8",
        newline="\n",
    )
    return path


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    return bare


@pytest.fixture
def clone_a(tmp_path: Path, remote: Path) -> Path:
    meta = make_clone(tmp_path / "a-notes")
    (meta / "memory").mkdir()
    (meta / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (meta / "memory" / "other.md").write_text(OTHER, encoding="utf-8", newline="\n")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    sync.set_remote(meta, str(remote))
    assert sync.push(meta)["ok"]
    return meta


@pytest.fixture
def clone_b(tmp_path: Path, remote: Path, clone_a: Path) -> Path:
    other = tmp_path / "b-notes"
    subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
    git(other, "config", "user.email", "b@b")
    git(other, "config", "user.name", "b")
    return other


def commit_line(meta: Path, name: str, text: str, message: str) -> None:
    (meta / "memory" / name).write_text(text, encoding="utf-8", newline="\n")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", message)


# ---- E ----------------------------------------------------------------------------------


def test_behind_and_clean_is_rebased_keeping_local_commits(clone_a: Path, clone_b: Path) -> None:
    commit_line(clone_b, "other.md", OTHER + "- From B [stated]\n", "b edit")
    git(clone_b, "push", "-q", "origin", "main")
    commit_line(clone_a, "profile.md", PROFILE + "- From A [stated]\n", "a edit")

    result = sync.integrate(clone_a)

    assert result["state"] == "rebased" and (result["ahead"], result["behind"]) == (1, 1)
    assert git(clone_a, "log", "--format=%s", "-3").splitlines() == ["a edit", "b edit", "init"]
    assert "From B" in (clone_a / "memory" / "other.md").read_text(encoding="utf-8")
    assert sync.push(clone_a)["ok"]
    assert (
        git(clone_a, "rev-parse", "HEAD") == git(clone_b, "ls-remote", "origin", "main").split()[0]
    )


def test_a_conflict_aborts_the_rebase_and_changes_nothing(clone_a: Path, clone_b: Path) -> None:
    commit_line(clone_b, "profile.md", "- B says this [stated]\n", "b edit")
    git(clone_b, "push", "-q", "origin", "main")
    commit_line(clone_a, "profile.md", "- A says that [stated]\n", "a edit")
    head = git(clone_a, "rev-parse", "HEAD")
    remote_head = git(clone_b, "rev-parse", "HEAD")

    result = sync.integrate(clone_a)

    assert result["state"] == "diverged"
    assert git(clone_a, "rev-parse", "HEAD") == head  # nothing dropped
    assert not (clone_a / ".git" / "rebase-merge").exists()
    assert (clone_a / "memory" / "profile.md").read_text(encoding="utf-8") == (
        "- A says that [stated]\n"
    )
    assert sync.status(clone_a)["diverged"] == {"ahead": 1, "behind": 1}

    pushed = sync.push(clone_a)  # never forced: the remote keeps B's commit
    assert pushed["ok"] is False and pushed["error"] == sync.DIVERGED_ERROR
    assert pushed["diverged"] == {"ahead": 1, "behind": 1}
    assert git(clone_a, "ls-remote", "origin", "main").split()[0] == remote_head
    assert git(clone_a, "rev-parse", "HEAD") == head


def test_behind_with_a_dirty_tree_touches_nothing(clone_a: Path, clone_b: Path) -> None:
    commit_line(clone_b, "other.md", OTHER + "- From B [stated]\n", "b edit")
    git(clone_b, "push", "-q", "origin", "main")
    (clone_a / "memory" / "profile.md").write_text(PROFILE + "- unsaved\n", encoding="utf-8")

    assert sync.integrate(clone_a)["state"] == "dirty"
    assert "unsaved" in (clone_a / "memory" / "profile.md").read_text(encoding="utf-8")
    assert sync.push(clone_a)["ok"] is False


def test_up_to_date_and_no_remote(clone_a: Path, tmp_path: Path) -> None:
    assert sync.integrate(clone_a)["state"] == "current"
    assert sync.integrate(make_clone(tmp_path / "lonely"))["state"] == "none"


def test_start_check_rebases_in_the_background(clone_a: Path, clone_b: Path) -> None:
    commit_line(clone_b, "other.md", OTHER + "- From B [stated]\n", "b edit")
    git(clone_b, "push", "-q", "origin", "main")

    thread = autosync.start_check(clone_a)
    assert thread is not None
    thread.join(20)

    assert "From B" in (clone_a / "memory" / "other.md").read_text(encoding="utf-8")
    assert autosync.start_check(make_clone(clone_a.parent / "none")) is None


# ---- D ----------------------------------------------------------------------------------


@pytest.fixture
def auto(tmp_path: Path) -> Iterator[autosync.AutoPush]:
    config = tmp_path / "config.toml"
    config.write_text('[memory]\npush = "auto"\n', encoding="utf-8")
    pusher = autosync.AutoPush(delay=0.2)
    autosync.install(config, pusher)
    yield pusher
    pusher.cancel_all()
    repository.commit_listener = None


def wait_for(check, seconds: float = 10.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def remote_head(meta: Path) -> str:
    return git(meta, "ls-remote", "origin", "main").split()[0]


def test_auto_push_is_debounced_and_follows_commits(clone_a: Path, auto: autosync.AutoPush) -> None:
    store = MemoryStore(clone_a)
    for index in range(3):
        version = store.read("profile.md")["version"]
        store.append("profile.md", f"- Fact {index} [stated]", version)
    assert auto.pending() == 1  # three commits, one waiting push

    assert wait_for(lambda: remote_head(clone_a) == git(clone_a, "rev-parse", "HEAD"))
    assert sync.status(clone_a)["auto_error"] is None


def test_auto_push_failure_is_kept_for_the_sync_bar(
    clone_a: Path, auto: autosync.AutoPush, tmp_path: Path
) -> None:
    git(clone_a, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    store = MemoryStore(clone_a)
    store.append("profile.md", "- Fact [stated]", store.read("profile.md")["version"])

    assert wait_for(lambda: sync.status(clone_a)["auto_error"] is not None)
    assert git(clone_a, "log", "-1", "--format=%s") == "memory: append profile.md"  # write kept


def test_no_push_when_the_mode_is_manual_or_there_is_no_remote(
    clone_a: Path, tmp_path: Path
) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[memory]\npush = "manual"\n', encoding="utf-8")
    pusher = autosync.AutoPush(delay=0.1)
    autosync.install(config, pusher)
    try:
        store = MemoryStore(clone_a)
        store.append("profile.md", "- Fact [stated]", store.read("profile.md")["version"])
        assert pusher.pending() == 0
    finally:
        repository.commit_listener = None


def test_the_default_push_mode_is_auto_only_with_a_remote() -> None:
    assert userdirs.memory_settings({"memory": {"remote": "git@x:y.git"}})["push"] == "auto"
    assert userdirs.memory_settings({})["push"] == "manual"
    explicit = {"memory": {"remote": "git@x:y.git", "push": "manual"}}
    assert userdirs.memory_settings(explicit)["push"] == "manual"
    assert userdirs.memory_settings({"memory": {"push": "auto"}})["push"] == "auto"


def test_a_memory_imported_without_the_remote_gets_it_on_its_next_write(
    tmp_path: Path,
) -> None:
    """A repo without ``chassis-backup`` still reaches the backup repository."""
    bare = tmp_path / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    meta = make_clone(tmp_path / "user-memory")
    (meta / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    config = tmp_path / "config.toml"
    config.write_text(f"[memory]\npush = \"auto\"\nbackup = '{bare}'\n", encoding="utf-8")
    pusher = autosync.AutoPush(delay=0.2)
    autosync.install(config, pusher)
    try:
        assert sync.remote_url(meta, backup.BACKUP_REMOTE) == ""
        repository.notify_commit(MemoryStore(meta, scope="user", memory_dir=meta))
        assert wait_for(lambda: sync.remote_url(meta, backup.BACKUP_REMOTE) == str(bare))
        assert wait_for(lambda: bool(git(bare, "branch", "--list", "user")))

        project = tmp_path / "shop" / ".chassis"
        project.mkdir(parents=True)
        (project / "chassis.toml").write_text('[project]\nid = "shop-1234"\n', encoding="utf-8")
        (project / "memory").mkdir()
        (project / "memory" / "project.md").write_text(PROFILE, encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        git(project, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
        git(project, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
        assert sync.remote_url(project, backup.BACKUP_REMOTE) == ""
        repository.notify_commit(MemoryStore(project))
        assert wait_for(lambda: sync.remote_url(project, backup.BACKUP_REMOTE) == str(bare))
        assert wait_for(lambda: bool(git(bare, "branch", "--list", "project/shop-1234")))
    finally:
        pusher.cancel_all()
        repository.commit_listener = None
