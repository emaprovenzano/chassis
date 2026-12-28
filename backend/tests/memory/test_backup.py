"""One backup repository with a branch per memory, the backup file, listing and restore."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from chassis import cli
from chassis.commands import server as server_cmd
from chassis.core import discovery, safefs, tomlfile, userdirs
from chassis.core.config import AppSettings
from chassis.init import plan as init_plan
from chassis.memory import backup, sync
from chassis.memory.usermem import UserMemory
from chassis.projects.repository import ProjectRegistry


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CHASSIS_ROOT", raising=False)
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def bare(path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "--bare", str(path)], check=True)
    return path


def project(tmp_path: Path, name: str = "shop") -> Path:
    root = tmp_path / "work" / name
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert cli.main(["init", str(root), "--yes"]) == 0
    return root


def branches(repo: Path) -> list[str]:
    return git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def setup(tmp_path: Path) -> tuple[UserMemory, Path, ProjectRegistry, list[backup.Store]]:
    user = UserMemory.default()
    user.ensure()
    root = project(tmp_path)
    registry = ProjectRegistry(userdirs.projects_file())
    registry.add(root)
    return user, root, registry, backup.stores(user, registry.list())


# ---- part 1 -------------------------------------------------------------------------------


def test_branch_names_come_from_the_project_id_in_its_chassis_toml(tmp_path: Path) -> None:
    user, root, _, items = setup(tmp_path)
    ident = discovery.project_id(root)
    assert ident is not None
    assert [(i.branch, i.name) for i in items] == [
        ("user", "user"),
        (f"project/{ident}", "shop"),
    ]


def test_every_store_pushes_its_branch_to_one_bare_repository(tmp_path: Path) -> None:
    user, root, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    rows = backup.push_all(items, str(remote), tmp_path / "state")
    assert [r["ok"] for r in rows] == [True, True]
    assert sorted(branches(remote)) == sorted(i.branch for i in items)
    assert (
        git(remote, "show", "user:profile.md")
        == (user.directory / "profile.md").read_text().strip()
    )
    # the stores are left on their own branch, without an upstream on the backup
    assert sync.unpushed(user.directory, backup.BACKUP_REMOTE, "user") == 0
    assert sync.remote_url(user.directory) == ""  # origin untouched
    assert set(backup.last_pushes(tmp_path / "state")) == {i.branch for i in items}


def test_a_project_with_its_own_origin_pushes_to_both(tmp_path: Path) -> None:
    _, root, _, items = setup(tmp_path)
    meta = root / ".chassis"
    team = bare(tmp_path / "team.git")
    sync.set_remote(meta, str(team))
    backup_repo = bare(tmp_path / "backup.git")
    assert sync.push(meta)["ok"]
    backup.push_all(items, str(backup_repo))
    head = git(meta, "rev-parse", "HEAD")
    assert git(team, "rev-parse", git(meta, "rev-parse", "--abbrev-ref", "HEAD")) == head
    assert git(backup_repo, "rev-parse", items[1].branch) == head
    assert git(meta, "rev-parse", "--abbrev-ref", "@{u}").startswith("origin/")


def test_integrate_works_per_branch_and_never_forces(tmp_path: Path) -> None:
    user, _, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    # another machine adds a commit to the user branch
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", "-b", "user", str(remote), str(other)], check=True)
    (other / "extra.md").write_text("x\n")
    git(other, "add", "-A")
    git(other, "-c", "user.name=o", "-c", "user.email=o@o", "commit", "-qm", "other machine")
    git(other, "push", "-q", "origin", "user")
    # here: behind and clean -> rebased, then pushed on top
    result = sync.integrate(user.directory, user.store.lock_path, backup.BACKUP_REMOTE, "user")
    assert result["state"] == "rebased"
    assert (user.directory / "extra.md").exists()
    # a conflicting local and remote change -> diverged, nothing forced
    (other / "extra.md").write_text("remote\n")
    git(other, "-c", "user.name=o", "-c", "user.email=o@o", "commit", "-qam", "remote edit")
    git(other, "push", "-q", "origin", "user")
    (user.directory / "extra.md").write_text("local\n")
    git(user.directory, "add", "-A")
    git(user.directory, "-c", "user.name=l", "-c", "user.email=l@l", "commit", "-qm", "local edit")
    before = git(remote, "rev-parse", "user")
    result = sync.push(user.directory, user.store.lock_path, backup.BACKUP_REMOTE, "user")
    assert result["ok"] is False and "diverged" in result["error"]
    assert git(remote, "rev-parse", "user") == before


def test_a_url_with_a_password_is_refused(tmp_path: Path) -> None:
    with pytest.raises(backup.BackupError):
        backup.check_url("https://me:secret@example.com/x.git")
    backup.check_url("git@example.com:me/x.git")
    backup.check_url("https://example.com/x.git")
    assert (
        backup.scrub("fatal: https://me:secret@example.com/x.git")
        == "fatal: https://example.com/x.git"
    )


def test_on_stop_pushes_the_backup_and_writes_the_local_copy(tmp_path: Path) -> None:
    _, root, registry, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    folder = tmp_path / "synced"
    tomlfile.update(
        userdirs.config_dir(),
        userdirs.config_dir() / "config.toml",
        {"memory": {"push": "on-stop", "backup": str(remote), "backup_dir": str(folder)}},
    )
    server_cmd._push_on_stop(AppSettings(), SimpleNamespace(registry=registry))
    assert sorted(branches(remote)) == sorted(i.branch for i in items)
    first = (folder / backup.BUNDLE_NAME).read_bytes()
    assert first
    server_cmd._push_on_stop(AppSettings(), SimpleNamespace(registry=registry))
    assert not list(folder.glob("*.tmp"))  # replaced, never left half written


def test_backup_dir_alone_writes_the_file_even_when_push_is_manual(tmp_path: Path) -> None:
    _, _, registry, _ = setup(tmp_path)
    folder = tmp_path / "synced"
    tomlfile.update(
        userdirs.config_dir(),
        userdirs.config_dir() / "config.toml",
        {"memory": {"backup_dir": str(folder)}},
    )
    server_cmd._push_on_stop(AppSettings(), SimpleNamespace(registry=registry))
    assert (folder / backup.BUNDLE_NAME).is_file()


# ---- parts 2 to 4 ---------------------------------------------------------------------------


def export_file(tmp_path: Path) -> tuple[Path, list[backup.Store]]:
    _, _, _, items = setup(tmp_path)
    target = tmp_path / "out" / "all.bundle"
    assert cli.main(["memory", "export", str(target)]) == 0
    return target, items


def test_export_makes_a_bundle_with_a_branch_per_memory_and_leaves_nothing_behind(
    tmp_path: Path,
) -> None:
    target, items = export_file(tmp_path)
    heads = subprocess.run(
        ["git", "bundle", "list-heads", str(target)], capture_output=True, text=True, check=True
    ).stdout
    assert sorted(line.split()[1] for line in heads.splitlines() if "refs/heads" in line) == sorted(
        f"refs/heads/{i.branch}" for i in items
    )
    assert [p.name for p in target.parent.iterdir()] == ["all.bundle"]


def test_backups_lists_the_branches_with_names_and_dates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target, items = export_file(tmp_path)
    rows = backup.list_backups(str(target))
    assert [(r["kind"], r["name"]) for r in rows] == [("user", ""), ("project", "shop")]
    assert rows[1]["id"] == items[1].branch.removeprefix("project/")
    assert rows[1]["updated"][:2] == "20"
    capsys.readouterr()
    assert cli.main(["mem", "backups", str(target)]) == 0
    assert "project shop" in capsys.readouterr().out
    # the same for a repository
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    assert [r["branch"] for r in backup.list_backups(str(remote))] == [i.branch for i in items]


def test_list_ignores_branches_chassis_did_not_make(tmp_path: Path) -> None:
    _, _, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    git(items[0].directory, "push", "-q", str(remote), "HEAD:refs/heads/main")  # an old branch
    assert [r["branch"] for r in backup.list_backups(str(remote))] == [i.branch for i in items]


def test_restore_the_user_memory_into_an_empty_folder(tmp_path: Path) -> None:
    target, _ = export_file(tmp_path)
    user = UserMemory.default()
    (user.directory / "profile.md").write_text("- I like tests [stated]\n")
    git(user.directory, "add", "-A")
    git(user.directory, "commit", "-qm", "mine")
    target.unlink()
    assert cli.main(["memory", "export", str(target)]) == 0
    safefs.rmtree(user.directory)  # a clean machine
    assert cli.main(["memory", "restore", str(target), "--user"]) == 0
    assert "I like tests" in (user.directory / "profile.md").read_text()
    assert git(user.directory, "log", "--format=%s", "-1") == "mine"
    assert git(user.directory, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert sync.remote_url(user.directory) == ""  # a file is not a backup repository


def test_restore_is_refused_into_a_user_memory_with_content_and_changes_nothing(
    tmp_path: Path,
) -> None:
    target, _ = export_file(tmp_path)
    user = UserMemory.default()
    (user.directory / "profile.md").write_text("- Mine alone [stated]\n")
    git(user.directory, "add", "-A")
    git(user.directory, "commit", "-qm", "mine")
    before = git(user.directory, "rev-parse", "HEAD")
    assert cli.main(["memory", "restore", str(target), "--user"]) == 1
    assert git(user.directory, "rev-parse", "HEAD") == before
    assert "Mine alone" in (user.directory / "profile.md").read_text()


def test_a_fresh_user_memory_made_by_the_first_run_is_replaced(tmp_path: Path) -> None:
    target, _ = export_file(tmp_path)
    safefs.rmtree(UserMemory.default().directory)
    UserMemory.default().ensure()  # what choosing a language does: one chassis commit
    assert cli.main(["memory", "restore", str(target), "--user"]) == 0


def test_a_user_memory_with_only_the_onboarding_identity_is_replaced_at_once(
    tmp_path: Path,
) -> None:
    """The "You" step's profile write is chassis's own state, not the person's content."""
    target, _ = export_file(tmp_path)
    user = UserMemory.default()
    user.set_identity({"name": "Ada", "language": "en", "theme": "dark"})

    assert backup.user_has_content(user) is False
    assert backup.list_backups(str(target), user)[0]["has_content"] is False

    backup.restore_user(user, str(target))

    assert "Ada" not in (user.directory / "profile.md").read_text(encoding="utf-8")


def test_a_user_memory_already_on_the_branch_head_is_a_success_with_nothing_to_do(
    tmp_path: Path,
) -> None:
    target, _ = export_file(tmp_path)
    user = UserMemory.default()
    backup.restore_user(user, str(target))
    head = git(user.directory, "rev-parse", "HEAD")

    backup.restore_user(user, str(target))

    assert git(user.directory, "rev-parse", "HEAD") == head


def test_a_restore_from_another_backup_replaces_the_tracking_ref(tmp_path: Path) -> None:
    """A second backup has an unrelated history: the tracking ref of the first is overwritten."""
    first, _ = export_file(tmp_path)
    user = UserMemory.default()
    backup.restore_user(user, str(first))

    second = bare(tmp_path / "second.git")
    work = tmp_path / "other"
    work.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    (work / "profile.md").write_text(
        "---\nname: profile\ntype: user\ndescription: Who the user is\n"
        "updated: 2026-12-01\n---\n## Identity\n\n- Name: Grace [stated]\n",
        encoding="utf-8",
    )
    (work / "preferences.md").write_text(
        "---\nname: preferences\ntype: user\ndescription: How the user works\n"
        "updated: 2026-12-01\n---\n## Communication\n\n## Work style\n\n## Safety\n",
        encoding="utf-8",
    )
    git(work, "add", "-A")
    git(work, "commit", "-qm", "another user memory")
    git(work, "push", "-q", str(second), "HEAD:refs/heads/user")

    backup.restore_user(user, str(second))

    assert "Grace" in (user.directory / "profile.md").read_text(encoding="utf-8")
    assert git(user.directory, "remote") == "chassis-backup"


def test_a_user_memory_with_content_needs_the_confirmation_and_keeps_the_old_one(
    tmp_path: Path,
) -> None:
    target, _ = export_file(tmp_path)
    user = UserMemory.default()
    (user.directory / "preferences.md").write_text(
        "## Communication\n\n- Short answers [stated]\n", encoding="utf-8"
    )
    git(user.directory, "add", "-A")
    git(user.directory, "commit", "-qm", "mine")
    old = git(user.directory, "rev-parse", "HEAD")
    assert backup.user_has_content(user) is True

    with pytest.raises(backup.MemoryHasContent):
        backup.restore_user(user, str(target))
    assert git(user.directory, "rev-parse", "HEAD") == old

    backup.restore_user(user, str(target), keep_current=True)
    kept = next(
        branch for branch in branches(user.directory) if branch.startswith("before-import-")
    )
    assert git(user.directory, "rev-parse", kept) == old
    assert "Short answers" in git(user.directory, "show", f"{kept}:preferences.md")
    assert "Short answers" not in (user.directory / "preferences.md").read_text(encoding="utf-8")


def test_restore_from_an_address_makes_it_the_backup_and_keeps_projects_waiting(
    tmp_path: Path,
) -> None:
    _, root, registry, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    ident = items[1].branch.removeprefix("project/")
    registry.remove(registry.list()[0].id)  # the project is not on this machine any more
    safefs.rmtree(UserMemory.default().directory)
    assert cli.main(["memory", "restore", str(remote), "--all"]) == 0
    saved = userdirs.memory_settings(tomlfile.read(userdirs.config_dir() / "config.toml"))
    assert saved["backup"] == str(remote)
    assert sync.remote_url(UserMemory.default().directory, backup.BACKUP_REMOTE) == str(remote)
    assert [(r["id"], r["name"]) for r in backup.restorables(userdirs.state_dir())] == [
        (ident, "shop")
    ]


def test_a_restored_or_imported_memory_shows_nothing_to_send_until_the_next_commit(
    tmp_path: Path,
) -> None:
    """The fetched branch leaves its remote-tracking ref, so the count starts at 0."""
    _, root, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    branch = items[1].branch
    ident = branch.removeprefix("project/")
    assert ident

    restored = tmp_path / "restored" / ".chassis"
    backup.restore_branch(str(remote), branch, restored)
    assert sync.remote_url(restored, backup.BACKUP_REMOTE) == str(remote)
    assert sync.unpushed(restored, backup.BACKUP_REMOTE, branch) == 0
    git(
        restored, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-qm", "x"
    )
    assert sync.unpushed(restored, backup.BACKUP_REMOTE, branch) == 1

    meta = tmp_path / "imported" / ".chassis"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "imported"\n\n[project]\nid = "test-import-01"\n', encoding="utf-8", newline="\n"
    )
    subprocess.run(["git", "init", "-q", str(meta)], check=True)
    backup.import_branch(str(remote), branch, meta, keep_current=False)
    assert sync.remote_url(meta, backup.BACKUP_REMOTE) == str(remote)
    assert sync.unpushed(meta, backup.BACKUP_REMOTE, branch) == 0
    git(meta, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-qm", "x")
    assert sync.unpushed(meta, backup.BACKUP_REMOTE, branch) == 1

    user = UserMemory.default()
    safefs.rmtree(user.directory)
    backup.restore_user(user, str(remote))
    assert sync.remote_url(user.directory, backup.BACKUP_REMOTE) == str(remote)
    assert sync.unpushed(user.directory, backup.BACKUP_REMOTE, "user") == 0
    git(
        user.directory,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "--allow-empty",
        "-qm",
        "x",
    )
    assert sync.unpushed(user.directory, backup.BACKUP_REMOTE, "user") == 1


def test_a_chosen_branch_replaces_the_memory_and_keeps_the_old_one_in_a_branch(
    tmp_path: Path,
) -> None:
    _, root, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    (root / ".chassis" / "memory" / "project.md").write_text("The shop sells socks.\n")
    git(root / ".chassis", "add", "-A")
    git(root / ".chassis", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "vision")
    ident = items[1].branch.removeprefix("project/")
    backup.push_all(items, str(remote))

    fresh = project(tmp_path, "copies")
    meta = fresh / ".chassis"
    old = git(meta, "rev-parse", "HEAD")
    assert backup.import_branch(str(remote), items[1].branch, meta, keep_current=True) == ident
    assert (meta / "memory" / "project.md").read_text() == "The shop sells socks.\n"
    assert discovery.project_id(fresh) == ident
    kept = [branch for branch in branches(meta) if branch.startswith("before-import-")]
    assert len(kept) == 1 and git(meta, "rev-parse", kept[0]) == old

    # a memory still on empty templates is replaced without keeping anything
    blank = project(tmp_path, "blank")
    (blank / ".chassis" / "history").mkdir()
    (blank / ".chassis" / "history" / "x.md").write_text("kept\n", encoding="utf-8")
    assert (
        backup.import_branch(str(remote), items[1].branch, blank / ".chassis", keep_current=False)
        == ident
    )
    assert (blank / ".chassis" / "memory" / "project.md").read_text() == "The shop sells socks.\n"
    assert (blank / ".chassis" / "history" / "x.md").read_text() == "kept\n"
    assert not [branch for branch in branches(blank / ".chassis") if branch.startswith("before")]


def test_import_keeps_the_uncommitted_and_untracked_memory_in_the_branch(tmp_path: Path) -> None:
    _, root, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    (root / ".chassis" / "memory" / "project.md").write_text("From the backup.\n")
    git(root / ".chassis", "add", "-A")
    git(root / ".chassis", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "vision")
    ident = items[1].branch.removeprefix("project/")
    backup.push_all(items, str(remote))

    fresh = project(tmp_path, "dirty")
    meta = fresh / ".chassis"
    (meta / "memory" / "project.md").write_text("Uncommitted vision.\n", encoding="utf-8")
    areas = meta / "memory" / "areas"
    areas.mkdir(exist_ok=True)
    (areas / "notes.md").write_text("- a loose fact [stated]\n", encoding="utf-8")

    assert backup.import_branch(str(remote), items[1].branch, meta, keep_current=True) == ident

    kept = next(branch for branch in branches(meta) if branch.startswith("before-import-"))
    assert git(meta, "show", f"{kept}:memory/project.md") == "Uncommitted vision."
    assert git(meta, "show", f"{kept}:memory/areas/notes.md") == "- a loose fact [stated]"
    assert (meta / "memory" / "project.md").read_text() == "From the backup.\n"


def test_import_never_deletes_an_ignored_history_file(tmp_path: Path) -> None:
    _, root, _, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    (root / ".chassis" / "memory" / "project.md").write_text("From the backup.\n")
    git(root / ".chassis", "add", "-A")
    git(root / ".chassis", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "vision")
    backup.push_all(items, str(remote))

    fresh = project(tmp_path, "keeps")
    meta = fresh / ".chassis"
    (meta / "history").mkdir()
    (meta / "history" / "x.md").write_text("mine\n", encoding="utf-8")
    ident = items[1].branch.removeprefix("project/")

    assert backup.import_branch(str(remote), items[1].branch, meta, keep_current=True) == ident
    assert (meta / "history" / "x.md").read_text() == "mine\n"


def test_only_chassis_commits_tells_an_untouched_memory_from_one_with_content(
    tmp_path: Path,
) -> None:
    root = project(tmp_path)
    meta = root / ".chassis"
    assert backup.only_chassis_commits(meta) is True
    assert backup.only_chassis_commits(root) is False  # no memory repo at all
    (meta / "memory" / "project.md").write_text("The shop sells socks.\n")
    assert backup.only_chassis_commits(meta) is False  # an uncommitted change is content
    git(meta, "add", "-A")
    git(meta, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "memory: write")
    assert backup.only_chassis_commits(meta) is False  # a commit the user's work made


def test_a_failed_restore_leaves_the_folder_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "new" / ".chassis"
    with pytest.raises(backup.BackupError):
        backup.restore_branch(str(tmp_path / "nothing.bundle"), "user", folder)
    assert not (tmp_path / "new" / ".chassis").exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(backup.BackupError):
        backup.restore_branch(str(tmp_path / "nothing.bundle"), "user", empty)
    assert list(empty.iterdir()) == []


def test_restore_without_a_choice_asks_for_one(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["mem", "restore", "somewhere"]) == 2
    assert "choose what to restore" in capsys.readouterr().out


def test_the_download_name_has_the_user_and_the_local_minute() -> None:
    from datetime import datetime

    now = datetime(2026, 11, 19, 8, 5)
    assert backup.download_name("Ann Lee/x", now) == "Ann_Lee_x_chassis_mem_20261119-0805.bundle"
    assert backup.download_name("///", now) == "user_chassis_mem_20261119-0805.bundle"


def test_restore_never_queues_a_project_that_is_already_registered(tmp_path: Path) -> None:
    _, _, registry, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    ident = items[1].branch.removeprefix("project/")
    state = userdirs.state_dir()
    user = UserMemory.default()
    config = userdirs.config_dir() / "config.toml"

    done = backup.restore(
        str(remote), [backup.project_branch(ident)], user, config, state,
        backup.registered_ids(registry.list()),
    )  # fmt: skip

    assert done["projects"] == [] and done["already"] == [ident]
    assert backup.restorables(state) == []

    # without the id registered it is queued, as before
    done = backup.restore(str(remote), [backup.project_branch(ident)], user, config, state)
    assert done["projects"] == [ident] and done["already"] == []
    assert [r["id"] for r in backup.restorables(state)] == [ident]


def test_a_restored_memory_is_saved_at_the_backup_branch_date(tmp_path: Path) -> None:
    """A restored branch pushed nothing here, but its commit date is its last save."""
    from chassis.memory import user_service

    user, _, registry, items = setup(tmp_path)
    remote = bare(tmp_path / "backup.git")
    backup.push_all(items, str(remote))
    state = userdirs.state_dir()
    config = userdirs.config_dir() / "config.toml"
    branch = items[1].branch

    assert backup.restore(str(remote), ["user"], user, config, state)["user"] is True
    meta = tmp_path / "imported" / ".chassis"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "imported"\n\n[project]\nid = "test-import-01"\n', encoding="utf-8", newline="\n"
    )
    subprocess.run(["git", "init", "-q", str(meta)], check=True)
    backup.import_branch(str(remote), branch, meta, keep_current=False, state_dir=state)

    hub = SimpleNamespace(registry=registry)
    status = user_service.backup_status(hub, user, config, state)  # type: ignore[arg-type]

    saved = {row["branch"]: row["last_push"] for row in status["stores"]}
    assert saved["user"] == git(remote, "log", "-1", "--format=%cI", "user")
    assert saved[branch] == git(remote, "log", "-1", "--format=%cI", branch)
    assert all(saved.values())  # the header says saved, not "not yet"


def test_the_status_drops_waiting_entries_whose_project_is_registered(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from chassis.memory import user_service

    user, root, registry, items = setup(tmp_path)
    ident = items[1].branch.removeprefix("project/")
    state = userdirs.state_dir()
    backup.add_restorable(state, ident, "shop", "somewhere")
    backup.add_restorable(state, "other-id", "gone", "somewhere")
    config = userdirs.config_dir() / "config.toml"
    hub = SimpleNamespace(registry=registry)

    status = user_service.backup_status(hub, user, config, state)  # type: ignore[arg-type]

    assert [r["id"] for r in status["restorable"]] == ["other-id"]


# --- is the backup repository reachable ---


def test_an_empty_or_filled_repository_is_reachable_and_a_missing_one_is_not(
    tmp_path: Path,
) -> None:
    empty = tmp_path / "empty.git"
    subprocess.run(["git", "init", "-q", "--bare", str(empty)], check=True)
    assert backup.check_reachable(str(empty)) == {"ok": True}
    assert backup.check_reachable(str(tmp_path / "none.git")) == {
        "ok": False,
        "reason": "not_found",
    }


def test_a_password_in_the_address_is_invalid_and_never_run() -> None:
    assert backup.check_reachable("https://me:pw@h/x.git") == {"ok": False, "reason": "invalid"}
    assert backup.check_reachable("--upload-pack=x") == {"ok": False, "reason": "invalid"}


def test_the_check_never_prompts_and_a_slow_host_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def slow(*_args: Any, **kwargs: Any) -> None:
        seen.update(kwargs)
        raise subprocess.TimeoutExpired("git", 15)

    monkeypatch.setattr(backup, "git_run", slow)
    assert backup.check_reachable("git@h:me/x.git") == {"ok": False, "reason": "timeout"}
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert "BatchMode=yes" in seen["env"]["GIT_SSH_COMMAND"]


@pytest.mark.parametrize(
    ("stderr", "reason"),
    [
        ("git@github.com: Permission denied (publickey).", "auth"),
        (
            "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
            "auth",
        ),
        (
            "remote: Repository not found.\nfatal: repository 'https://x/y.git/' not found",
            "not_found",
        ),
        ("fatal: unable to access 'https://x/': Could not resolve host: x", "unreachable"),
        ("ssh: connect to host x port 22: Connection timed out", "unreachable"),
        (
            "unable to access 'https://x/': Failed to connect: Couldn't connect to server",
            "unreachable",
        ),
        ("Host key verification failed.", "host_key"),
        ("something else", "failed"),
    ],
)
def test_git_messages_become_one_reason(stderr: str, reason: str) -> None:
    assert backup.reason_of(stderr) == reason


# --- is there an SSH key to offer ---


def test_an_ssh_key_is_a_key_pair_in_ssh_dir_or_an_agent_with_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup.Path, "home", lambda: tmp_path)
    agent = {"code": 1}

    def ssh_add(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(["ssh-add"], agent["code"], b"", b"")

    monkeypatch.setattr(backup.subprocess, "run", ssh_add)
    assert backup.ssh_key_present() is False  # no ~/.ssh, an agent with no keys

    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id_ed25519").write_text("private", encoding="utf-8")
    assert backup.ssh_key_present() is False  # a private file with no .pub is not a pair
    (tmp_path / ".ssh" / "id_ed25519.pub").write_text("public", encoding="utf-8")
    assert backup.ssh_key_present() is True

    (tmp_path / ".ssh" / "id_ed25519.pub").unlink()
    agent["code"] = 0
    assert backup.ssh_key_present() is True  # the agent holds keys
