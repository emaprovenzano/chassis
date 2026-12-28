"""``core/safefs.py``: writes stay under their base, a symlink only followed inside."""

from __future__ import annotations

import errno
import os
import stat
import sys
from pathlib import Path

import pytest

from chassis.core import safefs


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_symlink_inside_the_base_is_written_through(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    real = base / "AGENTS.md"
    real.write_text("old\n", encoding="utf-8")
    link = base / "CLAUDE.md"
    link.symlink_to("AGENTS.md")

    safefs.write_text(base, link, "new\n")

    assert link.is_symlink()
    assert real.read_text(encoding="utf-8") == "new\n"


def test_a_symlink_to_outside_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("keep\n", encoding="utf-8")
    (base / "notes.md").symlink_to(outside)

    with pytest.raises(safefs.UnsafePath):
        safefs.write_text(base, base / "notes.md", "changed\n")

    assert outside.read_text(encoding="utf-8") == "keep\n"


def test_a_parent_that_leaves_the_base_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (base / "link").symlink_to(outside)

    with pytest.raises(safefs.UnsafePath):
        safefs.write_text(base, base / "link" / "file.md", "x\n")

    assert not (outside / "file.md").exists()


def test_dotdot_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(safefs.UnsafePath):
        safefs.write_text(base, base / ".." / "escaped.md", "x\n")
    assert not (tmp_path / "escaped.md").exists()


def test_a_new_file_gets_the_umask_mode(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    before = os.umask(0)
    os.umask(before)
    path = base / "new.md"

    safefs.write_text(base, path, "x\n")

    assert _mode(path) == 0o666 & ~before


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_private_is_readable_by_the_user_only(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    path = base / "secret.md"

    safefs.write_text(base, path, "x\n", private=True)

    assert _mode(path) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_keep_mode_keeps_the_existing_mode(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    path = base / "script.sh"
    path.write_text("old\n", encoding="utf-8")
    os.chmod(path, 0o755)

    safefs.write_bytes(base, path, b"new\n", keep_mode=True)

    assert _mode(path) == 0o755
    assert path.read_bytes() == b"new\n"


def test_a_failed_write_leaves_no_temp_behind(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    path = base / "target.md"
    path.mkdir()  # a directory in the file's place: the replace fails

    with pytest.raises(OSError):
        safefs.write_text(base, path, "x\n")

    assert list(base.glob(".*.tmp")) == []


def test_append_text_creates_the_file_and_keeps_the_old_lines(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    path = base / "history" / "sessions" / "log.md"

    safefs.append_text(base, path, "one\n")
    safefs.append_text(base, path, "two\n")

    assert path.read_text(encoding="utf-8") == "one\ntwo\n"


def test_move_and_remove_stay_inside(tmp_path: Path) -> None:
    base = tmp_path / "base"
    (base / "specs").mkdir(parents=True)
    (base / "specs" / "S-00001.md").write_text("x\n", encoding="utf-8")

    safefs.move(base, base / "specs" / "S-00001.md", base / "specs" / "S-00002.md")
    assert (base / "specs" / "S-00002.md").is_file()

    safefs.remove(base, base / "specs")
    assert not (base / "specs").exists()


def test_remove_takes_the_link_not_its_target(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("keep\n", encoding="utf-8")
    (base / "notes.md").symlink_to(outside)

    safefs.remove(base, base / "notes.md")

    assert not (base / "notes.md").exists()
    assert outside.read_text(encoding="utf-8") == "keep\n"


def test_move_refuses_a_destination_that_links_outside(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    src = base / "S-00001.md"
    src.write_text("x\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (base / "archive").symlink_to(outside)

    with pytest.raises(safefs.UnsafePath):
        safefs.move(base, src, base / "archive")

    assert src.is_file()
    assert list(outside.iterdir()) == []


def test_unsafe_path_is_an_os_error(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(OSError):
        safefs.inside(base, tmp_path / "elsewhere.md")


def test_a_write_under_a_git_folder_of_the_base_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "root"
    (base / ".git").mkdir(parents=True)
    config = base / ".git" / "config"
    config.write_text("old\n", encoding="utf-8")

    with pytest.raises(safefs.UnsafePath):
        safefs.write_text(base, config, "new\n")

    assert config.read_text(encoding="utf-8") == "old\n"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
def test_a_write_through_a_link_into_git_keeps_the_hook_as_it_is(tmp_path: Path) -> None:
    base = tmp_path / "root"
    hooks = base / ".git" / "hooks"
    hooks.mkdir(parents=True)
    hook = hooks / "post-checkout"
    hook.write_text("#!/bin/sh\necho keep\n", encoding="utf-8", newline="\n")
    os.chmod(hook, 0o755)
    (base / "x.md").symlink_to(".git/hooks/post-checkout")

    with pytest.raises(safefs.UnsafePath):
        safefs.write_text(base, base / "x.md", "gone\n")

    assert hook.read_text(encoding="utf-8") == "#!/bin/sh\necho keep\n"
    assert _mode(hook) == 0o755


def test_the_git_dir_as_the_base_still_writes_info_exclude(tmp_path: Path) -> None:
    git = tmp_path / "root" / ".git"
    (git / "info").mkdir(parents=True)

    safefs.write_text(git, git / "info" / "exclude", ".chassis/\n")

    assert (git / "info" / "exclude").read_text(encoding="utf-8") == ".chassis/\n"


def test_a_github_workflows_file_is_written(tmp_path: Path) -> None:
    base = tmp_path / "root"
    path = base / ".github" / "workflows" / "a.yml"

    safefs.write_text(base, path, "on: push\n")

    assert path.read_text(encoding="utf-8") == "on: push\n"


def test_rmtree_deletes_a_folder_with_a_read_only_file_in_a_subfolder(tmp_path: Path) -> None:
    folder = tmp_path / "repo"
    nested = folder / ".git" / "objects" / "ab"
    nested.mkdir(parents=True)
    blob = nested / "cdef"
    blob.write_bytes(b"x")
    os.chmod(blob, 0o444)

    safefs.rmtree(folder)

    assert not folder.exists()


def test_writable_then_retry_makes_the_read_only_file_writable_and_retries(tmp_path: Path) -> None:
    path = tmp_path / "frozen"
    path.write_bytes(b"x")
    os.chmod(path, 0o444)
    calls: list[Path] = []

    def fake(target: Path) -> None:
        calls.append(target)

    safefs._writable_then_retry(  # noqa: SLF001
        fake, path, PermissionError(errno.EACCES, "denied")
    )

    assert path.stat().st_mode & stat.S_IWRITE
    assert calls == [path]


def test_writable_then_retry_reraises_other_errors(tmp_path: Path) -> None:
    path = tmp_path / "frozen"
    path.write_bytes(b"x")
    exc = OSError(errno.EIO, "io")

    with pytest.raises(OSError) as caught:
        safefs._writable_then_retry(  # noqa: SLF001
            lambda _target: None, path, exc
        )

    assert caught.value is exc


def test_rmtree_ignore_errors_does_not_raise_for_a_missing_folder(tmp_path: Path) -> None:
    safefs.rmtree(tmp_path / "missing", ignore_errors=True)


def test_a_move_into_a_git_folder_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "root"
    (base / ".git" / "hooks").mkdir(parents=True)
    src = base / "post-checkout"
    src.write_text("# keep\n", encoding="utf-8")

    with pytest.raises(safefs.UnsafePath):
        safefs.move(base, src, base / ".git" / "hooks" / "post-checkout")

    assert src.is_file() and not (base / ".git" / "hooks" / "post-checkout").exists()
