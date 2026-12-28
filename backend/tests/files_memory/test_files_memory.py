"""Files and memory read API against a tmp workspace with real git repos."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.memory.parser import parse_facts, split_frontmatter

TOKEN = "files-test-token"
AUTH = {"x-chassis-token": TOKEN}
PORT = 8766
BASE_URL = f"http://127.0.0.1:{PORT}"

PROFILE = """---
name: profile
description: Who the user is
aliases: [me, user]
updated: 2026-10-20
---
- Works on Linux [stated]
- Prefers tabs [accepted 2026-10-20]
- Old fact (log:2026-10-19) [stated]
not a fact
"""


def git(directory: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def make_repo(directory: Path) -> None:
    directory.mkdir()
    git(directory, "init", "-q", "-b", "main")
    (directory / "README.md").write_text("hi\n", encoding="utf-8", newline="\n")
    git(directory, "add", ".")
    git(directory, "commit", "-q", "-m", "init")


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    make_repo(root / "proj-notes")
    (root / "proj-notes" / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-files-001"\n', encoding="utf-8", newline="\n"
    )
    make_repo(root / "proj-be")
    (root / "proj-be" / "dirty.txt").write_text("x", encoding="utf-8", newline="\n")
    memory = root / "proj-notes" / "memory"
    (memory / "topics").mkdir(parents=True)
    (memory / "_inbox").mkdir()
    (memory / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (memory / "MEMORY.md").write_text("# Index\n", encoding="utf-8", newline="\n")
    (memory / "topics" / "product.md").write_text(
        "---\nname: product\ndescription: P\n---\n- a\n", encoding="utf-8", newline="\n"
    )
    (root / "sub").mkdir()
    (root / "sub" / "a.txt").write_text("a", encoding="utf-8", newline="\n")
    (root / "zeta.txt").write_text("z", encoding="utf-8", newline="\n")
    (root / ".claude").mkdir()
    (root / "node_modules").mkdir()
    (root / ".chassis").mkdir()
    (root / "bin.dat").write_bytes(b"ab\x00cd")
    (root / "big.txt").write_text("x" * (1024 * 1024 + 10), encoding="utf-8", newline="\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8", newline="\n")
    (root / "escape").symlink_to(outside)
    (root / "escape.txt").symlink_to(outside / "secret.txt")
    (memory / "leak.md").symlink_to(outside / "secret.txt")
    git(root / "proj-notes", "add", ".")
    git(root / "proj-notes", "commit", "-q", "-m", "docs: memory")
    return root


@pytest.fixture()
def client(workspace: Path) -> TestClient:
    settings = Settings(root=workspace, port=PORT, token=TOKEN, meta_dir=workspace / "proj-notes")
    return TestClient(create_app(settings), headers=AUTH, base_url=BASE_URL)


def test_tree_root(client: TestClient) -> None:
    body = client.get("/api/files/tree").json()

    assert body["path"] == ""
    names = [e["name"] for e in body["entries"]]
    assert names == [
        ".chassis",
        ".claude",
        "escape",
        "proj-be",
        "proj-notes",
        "sub",
        "big.txt",
        "bin.dat",
        "escape.txt",
        "zeta.txt",
    ]
    types = {e["name"]: e["type"] for e in body["entries"]}
    assert types["sub"] == "dir" and types["zeta.txt"] == "file"
    entries = {e["name"]: e for e in body["entries"]}
    assert entries["proj-be"]["repo"] is True
    assert entries["zeta.txt"]["size"] == 1
    assert "mtime" in entries["zeta.txt"]


def test_tree_subdir(client: TestClient) -> None:
    body = client.get("/api/files/tree?path=sub").json()

    assert body["path"] == "sub"
    assert body["entries"][0]["path"] == "sub/a.txt"


def test_repos(client: TestClient) -> None:
    repos = {r["path"]: r for r in client.get("/api/files/repos").json()}

    assert set(repos) == {"proj-notes", "proj-be"}
    assert repos["proj-be"]["branch"] == "main"
    assert repos["proj-be"]["dirty"] is True
    assert repos["proj-notes"]["dirty"] is False


def test_repos_without_commits(client: TestClient, workspace: Path) -> None:
    fresh = workspace / "fresh"
    fresh.mkdir()
    git(fresh, "init", "-q", "-b", "main")

    repos = {r["path"]: r for r in client.get("/api/files/repos").json()}

    assert repos["fresh"]["branch"] == "main"
    assert repos["fresh"]["empty"] is True


@pytest.mark.parametrize(
    "path",
    ["../outside", "sub/../../outside", "/etc/passwd", "escape", "escape/secret.txt", "escape.txt"],
)
def test_files_reject_escape(client: TestClient, path: str) -> None:
    assert client.get(f"/api/files/content?path={path}").status_code == 400
    assert client.get(f"/api/files/tree?path={path}").status_code == 400


def test_content_text(client: TestClient) -> None:
    body = client.get("/api/files/content?path=sub/a.txt").json()

    assert body["text"] == "a"
    assert body["encoding"] == "utf-8"
    assert body["truncated"] is False
    assert len(body["sha256"]) == 64


def test_content_binary(client: TestClient) -> None:
    body = client.get("/api/files/content?path=bin.dat").json()

    assert body["encoding"] == "binary"
    assert "text" not in body


def test_content_large_truncated(client: TestClient) -> None:
    body = client.get("/api/files/content?path=big.txt").json()

    assert body["truncated"] is True
    assert len(body["text"]) == 1024 * 1024
    assert body["size"] == 1024 * 1024 + 10


def test_content_missing_and_dir(client: TestClient) -> None:
    assert client.get("/api/files/content?path=nope").status_code == 404
    assert client.get("/api/files/content?path=sub").status_code == 400


def test_memory_listing(client: TestClient) -> None:
    body = client.get("/api/memory").json()

    assert body["root"] == "proj-notes/memory"
    files = {f["path"]: f for f in body["files"]}
    assert set(files) == {"profile.md", "MEMORY.md", "topics/product.md"}
    assert files["profile.md"]["group"] == "profile"
    assert files["profile.md"]["description"] == "Who the user is"
    assert files["profile.md"]["aliases"] == ["me", "user"]
    assert files["profile.md"]["updated"] == "2026-10-20"
    assert files["MEMORY.md"]["group"] == "index"
    assert files["topics/product.md"]["group"] == "topics"


def test_memory_file_facts(client: TestClient) -> None:
    body = client.get("/api/memory/file?path=profile.md").json()

    assert body["frontmatter"]["name"] == "profile"
    facts = body["facts"]
    assert [f["text"].split(" [")[0] for f in facts][:2] == ["Works on Linux", "Prefers tabs"]
    assert facts[0]["tags"] == [{"kind": "stated"}]
    assert facts[1]["tags"] == [{"kind": "accepted", "date": "2026-10-20"}]
    assert facts[2]["tags"] == [{"kind": "log", "date": "2026-10-19"}, {"kind": "stated"}]
    assert facts[0]["line"] == 7


@pytest.mark.parametrize("path", ["../profile.md", "/etc/passwd", "leak.md", "../../ws"])
def test_memory_file_rejects_escape(client: TestClient, path: str) -> None:
    assert client.get(f"/api/memory/file?path={path}").status_code == 400


def test_memory_history(client: TestClient) -> None:
    commits = client.get("/api/memory/history?limit=5").json()

    assert len(commits) == 1
    assert commits[0]["subject"] == "docs: memory"
    assert "memory/profile.md" in commits[0]["files"]
    assert len(commits[0]["sha"]) == 40


def test_parser_edge_cases() -> None:
    assert split_frontmatter("# no frontmatter\n")[0] == {}
    meta, body, start = split_frontmatter('---\nname: "x"\naliases: []\n---\n- f\n')
    assert meta == {"name": "x", "aliases": []}
    assert parse_facts(body, start)[0]["line"] == 5


SPEC_INDEX = """# Specs

## Open

| Spec | Title | Status | File |
|---|---|---|---|
| S-00045 | UI renewal | open | `S-00045-ui-renewal.md` |
| S-00045-006 | Collected fixes | open | `S-00045-006-fixes.md` |

## All specs

| Spec | Title | Status | Closed | Where |
|---|---|---|---|---|
| S-00001 | Backend skeleton | done | 2026-10, | `archive/2026-10/S-00001.md` |
| S-00045 | UI renewal | open |  | `S-00045-ui-renewal.md` |
"""


def test_specs_list_reads_the_index_tables(client: TestClient, workspace: Path) -> None:
    specs = workspace / "proj-notes" / "specs"
    specs.mkdir()
    (specs / "INDEX.md").write_text(SPEC_INDEX, encoding="utf-8", newline="\n")

    body = client.get("/api/memory/specs").json()

    assert body == [
        {"id": "S-00045", "title": "UI renewal", "status": "open", "file": "S-00045-ui-renewal.md"},
        {
            "id": "S-00045-006",
            "title": "Collected fixes",
            "status": "open",
            "file": "S-00045-006-fixes.md",
        },
        {
            "id": "S-00001",
            "title": "Backend skeleton",
            "status": "done",
            "file": "archive/2026-10/S-00001.md",
        },
    ]


def test_specs_list_is_empty_without_an_index(client: TestClient) -> None:
    assert client.get("/api/memory/specs").json() == []
