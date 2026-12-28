"""File editing (optimistic write), branch listing and git diff endpoints."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings

TOKEN = "files-write-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8767


def git(directory: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "proj-notes").mkdir()
    (root / "proj-notes" / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-files-002"\n', encoding="utf-8", newline="\n"
    )
    repo = root / "proj-be"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("one\n", encoding="utf-8", newline="\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "checkout", "-q", "-b", "feat/x")
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8", newline="\n")
    (repo / "b.txt").write_text("new\n", encoding="utf-8", newline="\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "feat")
    git(repo, "checkout", "-q", "main")
    (root / "notes.txt").write_text("hello\n", encoding="utf-8", newline="\n")
    (root / "bin.dat").write_bytes(b"a\x00b")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "x.js").write_text("x", encoding="utf-8", newline="\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8", newline="\n")
    (root / "link.txt").symlink_to(outside / "secret.txt")
    return root


@pytest.fixture()
def client(workspace: Path) -> TestClient:
    settings = Settings(root=workspace, port=PORT, token=TOKEN, meta_dir=workspace / "proj-notes")
    return TestClient(create_app(settings), headers=AUTH, base_url=f"http://127.0.0.1:{PORT}")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def put(client: TestClient, path: str, text: str, base: str):
    return client.put("/api/files/content", json={"path": path, "text": text, "base_sha256": base})


def test_write_replaces_content_when_base_matches(client: TestClient, workspace: Path) -> None:
    response = put(client, "notes.txt", "changed\n", sha("hello\n"))

    assert response.status_code == 200
    assert response.json()["sha256"] == sha("changed\n")
    assert (workspace / "notes.txt").read_text(encoding="utf-8") == "changed\n"
    assert [p.name for p in workspace.iterdir() if p.name.startswith(".chassis-edit-")] == []


def test_write_conflicts_when_file_changed(client: TestClient, workspace: Path) -> None:
    response = put(client, "notes.txt", "mine\n", sha("stale\n"))

    assert response.status_code == 409
    assert (workspace / "notes.txt").read_text(encoding="utf-8") == "hello\n"


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("missing.txt", 404),
        ("bin.dat", 400),
        ("node_modules/x.js", 403),
        ("link.txt", 400),
        ("../x.txt", 400),
        ("/etc/passwd", 400),
    ],
)
def test_write_refuses_unsafe_targets(client: TestClient, path: str, status: int) -> None:
    assert put(client, path, "x", "0" * 64).status_code == status


def test_branches_lists_local_branches(client: TestClient) -> None:
    body = client.get("/api/files/branches?repo=proj-be").json()

    assert body["current"] == "main"
    assert body["branches"] == ["feat/x", "main"]


def test_diff_between_branches(client: TestClient) -> None:
    body = client.get("/api/files/diff?repo=proj-be&base=main&head=feat/x").json()

    assert body["head"] == "feat/x"
    assert "+two" in body["diff"]
    assert {f["path"]: f["added"] for f in body["files"]} == {"a.txt": 1, "b.txt": 1}
    assert body["truncated"] is False


def default_branch_of(client: TestClient) -> str:
    repos = {r["path"]: r for r in client.get("/api/files/repos").json()}
    return repos["proj-be"]["default_branch"]


def test_default_branch_is_main_whatever_is_checked_out(
    client: TestClient, workspace: Path
) -> None:
    git(workspace / "proj-be", "checkout", "-q", "feat/x")

    assert default_branch_of(client) == "main"


def test_default_branch_of_a_master_repo_is_the_base_of_the_diff(
    client: TestClient, workspace: Path
) -> None:
    git(workspace / "proj-be", "branch", "-m", "main", "master")

    body = client.get("/api/files/diff?repo=proj-be&head=feat/x").json()

    assert default_branch_of(client) == "master"
    assert body["base"] == "master"
    assert "+two" in body["diff"]


def test_default_branch_follows_the_remote(client: TestClient, workspace: Path) -> None:
    repo = workspace / "proj-be"
    git(repo, "update-ref", "refs/remotes/origin/develop", "main")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")

    assert default_branch_of(client) == "origin/develop"  # no local branch yet
    assert client.get("/api/files/diff?repo=proj-be&head=feat/x").status_code == 200

    git(repo, "branch", "develop", "main")
    assert default_branch_of(client) == "develop"


def test_default_branch_ignores_a_remote_head_that_is_gone(
    client: TestClient, workspace: Path
) -> None:
    git(
        workspace / "proj-be",
        "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/gone",
    )  # fmt: skip

    assert default_branch_of(client) == "main"


def test_default_branch_without_a_known_name_is_the_current_one(
    client: TestClient, workspace: Path
) -> None:
    git(workspace / "proj-be", "branch", "-m", "main", "trunk")

    assert default_branch_of(client) == "trunk"


def test_diff_of_working_tree(client: TestClient, workspace: Path) -> None:
    (workspace / "proj-be" / "a.txt").write_text("changed\n", encoding="utf-8", newline="\n")

    body = client.get("/api/files/diff?repo=proj-be").json()

    assert body["base"] == "HEAD"
    assert body["head"] is None
    assert "+changed" in body["diff"]
    assert body["files"] == [{"path": "a.txt", "added": 1, "deleted": 1}]


def test_diff_of_working_tree_lists_new_untracked_files(
    client: TestClient, workspace: Path
) -> None:
    repo = workspace / "proj-be"
    (repo / "a.txt").write_text("changed\n", encoding="utf-8", newline="\n")
    (repo / "new.txt").write_text("x\ny\n", encoding="utf-8", newline="\n")
    (repo / "pic.bin").write_bytes(b"a\x00b")

    body = client.get("/api/files/diff?repo=proj-be").json()

    assert "+changed" in body["diff"]
    assert "new file mode" in body["diff"]
    assert "+x\n+y" in body["diff"]
    assert {"path": "a.txt", "added": 1, "deleted": 1} in body["files"]
    assert {"path": "new.txt", "added": 2, "deleted": 0} in body["files"]
    assert {"path": "pic.bin", "added": None, "deleted": None} in body["files"]


def test_diff_of_working_tree_leaves_out_ignored_files(client: TestClient, workspace: Path) -> None:
    repo = workspace / "proj-be"
    (repo / ".gitignore").write_text("secret.log\n", encoding="utf-8", newline="\n")
    (repo / "secret.log").write_text("hidden\n", encoding="utf-8", newline="\n")

    body = client.get("/api/files/diff?repo=proj-be").json()

    assert "+hidden" not in body["diff"]
    assert [item["path"] for item in body["files"]] == [".gitignore"]


def test_diff_between_branches_ignores_untracked_files(client: TestClient, workspace: Path) -> None:
    (workspace / "proj-be" / "new.txt").write_text("x\n", encoding="utf-8", newline="\n")

    body = client.get("/api/files/diff?repo=proj-be&base=main&head=feat/x").json()

    assert all(item["path"] != "new.txt" for item in body["files"])


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("repo=nope", 404),
        ("repo=node_modules", 404),
        ("repo=proj-be&head=--output=/tmp/x", 400),
        ("repo=proj-be&base=a..b&head=main", 400),
        ("repo=proj-be&head=no-such-branch", 400),
        ("repo=../ws", 400),
    ],
)
def test_diff_rejects_bad_input(client: TestClient, query: str, status: int) -> None:
    assert client.get(f"/api/files/diff?{query}").status_code == status


def test_paths_lists_files_without_excluded_dirs_or_symlinks(client: TestClient) -> None:
    body = client.get("/api/files/paths").json()

    assert "notes.txt" in body["paths"]
    assert "proj-be/a.txt" in body["paths"]
    assert not any(path.startswith(("node_modules/", "proj-be/.git/")) for path in body["paths"])
    assert "link.txt" not in body["paths"]
    assert body["truncated"] is False


def test_branches_and_diff_of_a_root_that_is_the_repo(tmp_path: Path) -> None:
    root = tmp_path / "solo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("one\n", encoding="utf-8", newline="\n")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    (root / "a.txt").write_text("one\ntwo\n", encoding="utf-8", newline="\n")
    (root / "solo-notes").mkdir()
    (root / "solo-notes" / "chassis.toml").write_text(
        'name = "solo"\n\n[project]\nid = "test-files-003"\n', encoding="utf-8", newline="\n"
    )
    settings = Settings(root=root, port=PORT, token=TOKEN, meta_dir=root / "solo-notes")
    solo = TestClient(create_app(settings), headers=AUTH, base_url=f"http://127.0.0.1:{PORT}")

    branches = solo.get("/api/files/branches?repo=.")
    diff = solo.get("/api/files/diff?repo=.&base=main")

    assert branches.status_code == 200
    assert branches.json()["current"] == "main"
    assert diff.status_code == 200
    assert "+two" in diff.json()["diff"]
    assert solo.get("/api/files/branches?repo=nope").status_code == 404
