"""Archive removes the worktrees of a finished spec, with real temporary git repos."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from chassis import cli
from chassis.runs.registry import RunRegistry
from chassis.runs.spec_cleanup import finish_spec

BRANCH = "feature/S-00001-demo"
SPEC_TEXT = f"# S-00001 — demo\n- Repos: app\n- Branch: {BRANCH}\n"


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, check=False)
    assert result.returncode == 0, f"git {' '.join(args)} failed: {result.stderr}"
    return result.stdout.strip()


class Project:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repos=("app",)) -> None:
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
        self.root = tmp_path / "project"
        self.root.mkdir()
        self.meta = self.root / ".chassis"
        self.meta.mkdir()
        (self.meta / "chassis.toml").write_text(
            'name = "demo"\n\n[project]\nid = "test-worktrees-0001"\n',
            encoding="utf-8",
            newline="\n",
        )
        (self.meta / "specs").mkdir()
        _git(self.meta, "init", "-q")
        _git(self.meta, "add", "-A")
        _git(self.meta, "commit", "-qm", "init")
        self.repos: dict[str, Path] = {}
        for repo in repos:
            path = self.root if repo == "." else self.root / repo
            path.mkdir(exist_ok=True)
            _git(path, "init", "-q")
            if repo == ".":
                exclude = path / ".git" / "info" / "exclude"
                exclude.write_text(
                    exclude.read_text(encoding="utf-8") + ".chassis/\n",
                    encoding="utf-8",
                    newline="\n",
                )
            (path / "file.txt").write_text("base\n", encoding="utf-8", newline="\n")
            _git(path, "add", ".")
            _git(path, "commit", "-qm", "init")
            self.repos[repo] = path
        self.state = tmp_path / "state" / "chassis" / "projects" / "test-worktrees-0001"
        self.worktrees = self.state / "worktrees"

    def write_spec(self, text: str = SPEC_TEXT, spec_id: str = "S-00001") -> Path:
        path = self.meta / "specs" / f"{spec_id}.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def worktree(
        self, repo: str = "app", branch: str = BRANCH, parent: str = "S-00001-demo"
    ) -> Path:
        target = self.worktrees / parent / (repo if repo != "." else "root")
        target.parent.mkdir(parents=True, exist_ok=True)
        _git(self.repos[repo], "worktree", "add", "-q", "-b", branch, str(target))
        return target

    def add_run(
        self,
        cwd: Path,
        *,
        status: str = "running",
        session_kind: str = "worker",
    ) -> None:
        runs = self.state / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        meta = {
            "run_id": "20261229-100000-S-00001",
            "task": "S-00001",
            "kind": "session",
            "connection": "demo",
            "model": "demo-model",
            "cwd": str(cwd),
            "status": status,
            "started_at": "2026-12-29T10:00:00+00:00",
            "session_kind": session_kind,
            "pid": os.getpid() if status == "running" else None,
        }
        (runs / f"{meta['run_id']}.meta.json").write_text(
            json.dumps(meta), encoding="utf-8", newline="\n"
        )


def test_archive_removes_a_clean_worktree_with_ignored_output_and_keeps_its_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch)
    repo = project.repos["app"]
    (repo / ".gitignore").write_text("target/\n", encoding="utf-8", newline="\n")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-qm", "ignore build output")
    project.write_spec()
    worktree = project.worktree()
    (worktree / "target").mkdir()
    (worktree / "target" / "build.o").write_bytes(b"x" * 1024)
    (worktree / "file.txt").write_text("unmerged work\n", encoding="utf-8", newline="\n")
    _git(worktree, "add", "file.txt")
    _git(worktree, "commit", "-qm", "work in the worktree")
    unmerged = _git(worktree, "rev-parse", "HEAD")

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["worktrees"] == [
        {"repo": "app", "path": str(worktree), "status": "removed", "reason": None}
    ]
    assert not worktree.exists()
    assert not worktree.parent.exists()
    assert _git(repo, "rev-parse", BRANCH) == unmerged
    assert (project.meta / "specs" / "archive").glob("*/S-00001.md")


@pytest.mark.parametrize("change", ["untracked", "modified"])
def test_a_dirty_worktree_is_kept_but_the_spec_is_archived(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    project = Project(tmp_path, monkeypatch)
    project.write_spec()
    worktree = project.worktree()
    if change == "untracked":
        (worktree / "notes.txt").write_text("keep me\n", encoding="utf-8", newline="\n")
    else:
        (worktree / "file.txt").write_text("changed\n", encoding="utf-8", newline="\n")

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["committed"] is True
    assert not (project.meta / "specs" / "S-00001.md").exists()
    assert list((project.meta / "specs" / "archive").glob("*/S-00001.md"))
    kept = result["worktrees"]
    assert len(kept) == 1
    assert kept[0]["status"] == "kept"
    assert kept[0]["reason"]
    assert worktree.exists()


def test_a_worktree_in_use_by_a_session_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch)
    project.write_spec()
    worktree = project.worktree()
    project.add_run(worktree, status="running")

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["worktrees"][0]["status"] == "kept"
    assert result["worktrees"][0]["reason"] == "in use by a session"
    assert worktree.exists()


def test_a_worker_in_the_common_folder_of_several_repos_keeps_all_the_worktrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch, repos=("app", "web"))
    project.write_spec("# S-00001 — demo\n- Repos: app, web\n- Branch: feature/S-00001-demo\n")
    app = project.worktree("app")
    web = project.worktree("web")
    project.add_run(app.parent, status="idle")

    result = finish_spec(project.root, project.meta, "S-00001")

    assert [item["status"] for item in result["worktrees"]] == ["kept", "kept"]
    assert all(item["reason"] == "in use by a session" for item in result["worktrees"])
    assert app.exists() and web.exists()


def test_the_spec_branch_checked_out_in_the_main_folder_is_never_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch)
    repo = project.repos["app"]
    _git(repo, "switch", "-q", "-c", BRANCH)
    project.write_spec()

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["worktrees"] == []
    assert repo.is_dir() and (repo / "file.txt").is_file()
    assert _git(repo, "branch", "--show-current") == BRANCH


def test_worktrees_outside_the_worktrees_folder_and_through_a_link_are_never_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch, repos=("outside", "linked"))
    project.write_spec(
        "# S-00001 — demo\n- Repos: outside, linked\n- Branch: feature/S-00001-demo\n"
    )
    outside = tmp_path / "elsewhere" / "outside-wt"
    outside.parent.mkdir(parents=True)
    _git(project.repos["outside"], "worktree", "add", "-q", "-b", BRANCH, str(outside))
    linked = project.worktree("linked")
    real = tmp_path / "real-linked-wt"
    shutil.move(str(linked), str(real))
    linked.symlink_to(real, target_is_directory=True)

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["worktrees"] == []
    assert outside.exists() and real.exists()
    assert _git(project.repos["outside"], "branch", "--list", BRANCH)
    assert _git(project.repos["linked"], "branch", "--list", BRANCH)


@pytest.mark.parametrize("repo_name", ["project", "."])
def test_a_single_repo_in_the_root_matches_the_name_written_in_the_spec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo_name: str
) -> None:
    project = Project(tmp_path, monkeypatch, repos=(".",))
    project.write_spec(f"# S-00001 — demo\n- Repos: {repo_name}\n- Branch: {BRANCH}\n")
    worktree = project.worktree(".")

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["worktrees"] == [
        {"repo": repo_name, "path": str(worktree), "status": "removed", "reason": None}
    ]
    assert not worktree.exists()
    assert not worktree.parent.exists()
    assert _git(project.root, "branch", "--list", BRANCH)


def test_unknown_session_state_keeps_the_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch)
    project.write_spec()
    worktree = project.worktree()
    (project.state / "runs").mkdir(parents=True)

    def fail(self: RunRegistry) -> list[object]:
        raise OSError("unreadable")

    monkeypatch.setattr(RunRegistry, "list", fail)

    result = finish_spec(project.root, project.meta, "S-00001")

    assert result["committed"] is True
    assert result["worktrees"] == [
        {
            "repo": "app",
            "path": str(worktree),
            "status": "kept",
            "reason": "could not check the sessions",
        }
    ]
    assert worktree.exists()


def test_a_spec_with_no_branch_is_archived_with_no_worktrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project(tmp_path, monkeypatch)
    project.write_spec("# S-00002 — no branch\n- Repos: app\n", spec_id="S-00002")

    result = finish_spec(project.root, project.meta, "S-00002")

    assert result["worktrees"] == []
    assert not (project.meta / "specs" / "S-00002.md").exists()
    assert list((project.meta / "specs" / "archive").glob("*/S-00002.md"))


def test_worktrees_command_lists_size_and_state_and_remove_fails_when_something_is_kept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = Project(tmp_path, monkeypatch)
    project.write_spec()
    open_wt = project.worktree("app", BRANCH, "S-00001-demo")
    (open_wt / "output.bin").write_bytes(b"x" * 2048)
    _git(open_wt, "add", "output.bin")
    _git(open_wt, "commit", "-qm", "output")
    other_branch = "feature/S-00002-other"
    archived_wt = project.worktree("app", other_branch, "S-00002-other")

    assert cli.main(["worktrees", "--root", str(project.root), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    by_branch = {row["branch"]: row for row in rows}
    assert by_branch[BRANCH]["state"] == "open"
    assert by_branch[other_branch]["state"] == "archived"
    assert by_branch[BRANCH]["size"] > 0

    capsys.readouterr()
    assert cli.main(["worktrees", "--root", str(project.root)]) == 0
    out = capsys.readouterr().out
    assert BRANCH in out and "open" in out and "archived" in out
    assert "total" in out.lower()

    (open_wt / "untracked.txt").write_text("keep\n", encoding="utf-8", newline="\n")
    assert cli.main(["worktrees", "remove", "S-00001", "--root", str(project.root)]) == 1
    out = capsys.readouterr().out
    assert "kept" in out and open_wt.exists()
    assert archived_wt.exists()

    (open_wt / "untracked.txt").unlink()
    assert cli.main(["worktrees", "remove", "S-00001", "--root", str(project.root)]) == 0
    assert not open_wt.exists()
    assert not open_wt.parent.exists()
    assert archived_wt.exists()
    assert _git(project.repos["app"], "branch", "--list", BRANCH)
