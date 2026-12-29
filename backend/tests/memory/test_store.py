"""MemoryStore unit tests (no MCP)."""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path

import pytest

from chassis.memory.repository import MemoryStore, StoreError, version_of

PROFILE = "- Works on Linux [stated]\n- Likes tests [accepted 2026-10-20]\n"
TOPIC = (
    "---\nname: prod\ndescription: Product rules\nupdated: 2026-10-20\n---\n"
    "## Rules\n- One fact [stated]\n- Another fact (log:2026-10-20)\n"
)


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "x-notes"
    (meta / "memory" / "topics").mkdir(parents=True)
    (meta / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (meta / "memory" / "topics" / "product.md").write_text(TOPIC, encoding="utf-8", newline="\n")
    (meta / "outside.md").write_text("secret\n", encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-store01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return meta


def commits(meta: Path) -> int:
    return int(git(meta, "rev-list", "--count", "HEAD"))


def test_list_read_search(meta: Path) -> None:
    store = MemoryStore(meta)
    listing = {e["path"]: e for e in store.list()}
    assert set(listing) == {"profile.md", "topics/product.md"}
    assert listing["topics/product.md"]["group"] == "topics"
    assert listing["topics/product.md"]["description"] == "Product rules"
    read = store.read("topics/product.md")
    assert read["frontmatter"]["name"] == "prod"
    assert read["version"] == version_of(TOPIC.encode())
    assert read["version"] == listing["topics/product.md"]["version"]
    hits = store.search("ANOTHER")
    assert hits == [
        {"path": "topics/product.md", "line": 8, "text": "- Another fact (log:2026-10-20)"}
    ]
    assert len(store.search("fact", limit=1)) == 1
    assert store.search("product")[0]["line"] == 0


def test_write_new_and_conflict(meta: Path) -> None:
    store = MemoryStore(meta)
    before = commits(meta)
    res = store.write("areas/a.md", "## S\n- fact [stated]\n")
    assert res["committed"] is True
    assert commits(meta) == before + 1
    assert git(meta, "show", "--name-only", "--pretty=format:%s", "HEAD").split() == [
        "memory:",
        "write",
        "areas/a.md",
        "memory/areas/a.md",
    ]
    with pytest.raises(StoreError) as err:
        store.write("areas/a.md", "x\n", "stale")
    assert err.value.code == "conflict"
    assert err.value.extra["version"] == res["version"]
    with pytest.raises(StoreError) as err:
        store.write("areas/a.md", "x\n")
    assert err.value.code == "conflict"
    ok = store.write("areas/a.md", "## S\n- new [stated]\n", res["version"])
    assert ok["version"] != res["version"]


def test_commit_only_touches_file(meta: Path) -> None:
    (meta / "other.txt").write_text("x", encoding="utf-8", newline="\n")
    git(meta, "add", "other.txt")
    store = MemoryStore(meta)
    store.write("topics/new.md", "- n [stated]\n")
    assert git(meta, "show", "--name-only", "--pretty=format:", "HEAD").split() == [
        "memory/topics/new.md"
    ]
    assert "other.txt" in git(meta, "diff", "--cached", "--name-only")


def test_str_replace(meta: Path) -> None:
    store = MemoryStore(meta)
    v = store.read("topics/product.md")["version"]
    with pytest.raises(StoreError) as err:
        store.str_replace("topics/product.md", "nope", "x", v)
    assert err.value.code == "not_found"
    with pytest.raises(StoreError) as err:
        store.str_replace("topics/product.md", "fact", "x", v)
    assert err.value.code == "ambiguous"
    with pytest.raises(StoreError) as err:
        store.str_replace("topics/product.md", "One fact", "x", "bad")
    assert err.value.code == "conflict"
    before = commits(meta)
    res = store.str_replace("topics/product.md", "One fact", "First fact", v)
    assert commits(meta) == before + 1
    assert "First fact [stated]" in store.read("topics/product.md")["body"]
    assert res["version"] == store.read("topics/product.md")["version"]


def test_append_and_forget(meta: Path) -> None:
    store = MemoryStore(meta)
    v = store.read("profile.md")["version"]
    res = store.append("profile.md", "Third [stated]", v)
    text = (meta / "memory" / "profile.md").read_text(encoding="utf-8")
    assert text == PROFILE + "- Third [stated]\n"
    with pytest.raises(StoreError) as err:
        store.append("profile.md", "Fourth [stated]", v)
    assert err.value.code == "conflict"
    with pytest.raises(StoreError) as err:
        store.forget("profile.md", "[stated]", res["version"])
    assert err.value.code == "ambiguous"
    res = store.forget("profile.md", "Likes tests", res["version"])
    assert (meta / "memory" / "profile.md").read_text(encoding="utf-8") == (
        "- Works on Linux [stated]\n- Third [stated]\n"
    )
    assert res["committed"] is True


def test_append_into_a_named_section(meta: Path) -> None:
    store = MemoryStore(meta)
    written = store.write(
        "topics/sections.md", "## First\n- a [stated]\n\n## Second\n- b [stated]\n"
    )

    store.apply(
        "append",
        "topics/sections.md",
        {"line": "c [stated]", "section": "first"},
        written["version"],
    )

    body = store.read("topics/sections.md")["body"]
    assert "## First\n- a [stated]\n- c [stated]\n\n## Second" in body


def test_append_into_an_empty_section_goes_under_the_heading(meta: Path) -> None:
    store = MemoryStore(meta)
    written = store.write("topics/sections.md", "## Empty\n\n## Full\n- x [stated]\n")

    store.apply(
        "append",
        "topics/sections.md",
        {"line": "y [stated]", "section": "Empty"},
        written["version"],
    )

    body = store.read("topics/sections.md")["body"]
    assert "## Empty\n- y [stated]\n\n## Full" in body


def test_append_into_a_missing_section_lists_the_headings(meta: Path) -> None:
    store = MemoryStore(meta)
    version = store.read("topics/product.md")["version"]

    with pytest.raises(StoreError) as err:
        store.apply(
            "append",
            "topics/product.md",
            {"line": "x [stated]", "section": "Nope"},
            version,
        )

    assert err.value.code == "section_not_found"
    assert err.value.extra["sections"] == ["Rules"]


@pytest.mark.parametrize(
    ("path", "content", "code"),
    [
        ("../outside.md", "x\n", "bad_path"),
        ("topics/../../outside.md", "x\n", "bad_path"),
        ("/etc/x.md", "x\n", "bad_path"),
        ("topics/a.txt", "x\n", "not_markdown"),
        ("weird/a.md", "x\n", "bad_path"),
        ("topics/a.md", "- key sk-abcdef123456 [stated]\n", "rejected:secret"),
        ("topics/a.md", "- AKIAABCDEFGHIJKLMNOP [stated]\n", "rejected:secret"),
        ("topics/a.md", "- ghp_abcdefghijklmnop [stated]\n", "rejected:secret"),
        ("topics/a.md", "-----BEGIN PRIVATE KEY-----\n", "rejected:secret"),
        ("topics/a.md", "- " + "a1b2c3d4" * 5 + " [stated]\n", "rejected:secret"),
        (
            "topics/a.md",
            "- base64 " + "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo/YWJjZGVm" + " [stated]\n",
            "rejected:secret",
        ),
        ("topics/a.md", "- ghp_" + "a" * 36 + " [stated]\n", "rejected:secret"),
        ("topics/a.md", "- no tag here\n", "rejected:no_provenance"),
        ("people/p.md", "- no tag here\n", "rejected:no_provenance"),
    ],
)
def test_rejections(meta: Path, path: str, content: str, code: str) -> None:
    store = MemoryStore(meta)
    before = commits(meta)
    with pytest.raises(StoreError) as err:
        store.write(path, content)
    assert err.value.code == code
    assert commits(meta) == before
    assert git(meta, "status", "--porcelain") == ""


def test_a_path_is_not_a_blob(meta: Path) -> None:
    store = MemoryStore(meta)
    line = (
        "- Styles live in chassis/frontend/src/globals/styles/ and src/Components/Button [stated]\n"
    )

    assert store.write("topics/p.md", line)["committed"] is True


def test_rejected_edit_leaves_file(meta: Path) -> None:
    store = MemoryStore(meta)
    v = store.read("profile.md")["version"]
    with pytest.raises(StoreError):
        store.append("profile.md", "untagged", v)
    with pytest.raises(StoreError):
        store.str_replace("profile.md", "Likes tests", "token ghp_abcdefghijk", v)
    assert (meta / "memory" / "profile.md").read_text(encoding="utf-8") == PROFILE


def test_exempt_frontmatter_headings_and_inbox(meta: Path) -> None:
    store = MemoryStore(meta)
    store.write("topics/b.md", "---\nname: b\n---\n# Heading\nprose line\n- ok [stated]\n")
    store.write("_inbox/n.md", "- untagged is fine here\n")
    store.write("MEMORY.md", "- untagged index row\n")


def test_condense_warning_and_no_git(tmp_path: Path) -> None:
    meta = tmp_path / "m-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "m"\n\n[project]\nid = "test-store-nogit"\n', encoding="utf-8", newline="\n"
    )
    store = MemoryStore(meta)
    res = store.write("topics/big.md", "".join(f"- f{i} [stated]\n" for i in range(201)))
    assert res["warning"] == "condense"
    assert res["committed"] is False
    assert (meta / "memory" / "topics" / "big.md").exists()


def test_concurrent_appends_never_corrupt_and_conflict_cleanly(meta: Path) -> None:
    import threading

    store = MemoryStore(meta)
    version = store.read("profile.md")["version"]
    outcomes: list[str] = []

    def add(n: int) -> None:
        try:
            store.append("profile.md", f"- Fact {n} [stated]", version)
            outcomes.append("ok")
        except StoreError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=add, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["conflict", "conflict", "conflict", "ok"]
    lines = (meta / "memory" / "profile.md").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert git(meta, "status", "--porcelain") == ""


def test_writes_wait_for_the_shared_lock(meta: Path) -> None:
    import threading
    import time

    from chassis.memory.history import exclusive

    store = MemoryStore(meta)
    version = store.read("profile.md")["version"]
    done = threading.Event()

    def add() -> None:
        store.append("profile.md", "- Waited [stated]", version)
        done.set()

    with exclusive(store.lock_path):
        worker = threading.Thread(target=add)
        worker.start()
        time.sleep(0.3)
        assert not done.is_set()
    worker.join(timeout=5)
    assert done.is_set()


def test_commit_settings_waits_for_the_memory_lock(meta: Path) -> None:
    import threading

    from chassis.memory.history import exclusive
    from chassis.memory.repository import commit_settings

    store = MemoryStore(meta)
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-store01"\n\n'
        '[appearance]\nproject_color = "#112233"\n',
        encoding="utf-8",
        newline="\n",
    )
    holding = threading.Event()
    release = threading.Event()
    done = threading.Event()

    def hold() -> None:
        with exclusive(store.lock_path):
            holding.set()
            release.wait(5)

    def commit() -> None:
        commit_settings(store)
        done.set()

    holder = threading.Thread(target=hold)
    holder.start()
    assert holding.wait(5)
    worker = threading.Thread(target=commit)
    worker.start()
    try:
        assert not done.wait(0.2)  # waiting for the lock another thread holds
    finally:
        release.set()
    assert done.wait(5)
    holder.join(timeout=5)
    worker.join(timeout=5)
    assert git(meta, "log", "-1", "--format=%s").strip() == "chassis: project settings"
    assert git(meta, "status", "--porcelain", "--", "chassis.toml") == ""


def test_writes_stamp_updated_and_list_exposes_type(meta: Path) -> None:
    store = MemoryStore(meta)
    v = store.read("topics/product.md")["version"]
    store.append("topics/product.md", "Stamped fact (log:2026-10-22)", v)
    entry = {e["path"]: e for e in store.list()}["topics/product.md"]
    assert entry["updated"] == date.today().isoformat()
    assert entry["type"] == ""
    store.write("topics/typed.md", "---\nname: t\ntype: project\n---\n- A fact [stated]\n")
    typed = {e["path"]: e for e in store.list()}["topics/typed.md"]
    assert typed["type"] == "project"
    assert typed["updated"] == date.today().isoformat()
    # files without frontmatter are untouched
    pv = store.read("profile.md")["version"]
    store.append("profile.md", "Plain fact [stated]", pv)
    assert store.read("profile.md")["frontmatter"] == {}


def test_index_warns_past_sixty_lines(meta: Path) -> None:
    store = MemoryStore(meta)
    res = store.write("MEMORY.md", "".join(f"line {i}\n" for i in range(61)))
    assert res["warning"] == "condense"
    assert "warning" not in store.write("topics/ok.md", "- a [stated]\n")


def test_commit_without_git_identity_uses_chassis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "none"))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(tmp_path / "none"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    meta = tmp_path / "x-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "x"\n\n[project]\nid = "test-store-id01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    res = MemoryStore(meta).write("topics/p.md", "- a fact [stated]\n")
    assert res["committed"] is True and "warning" not in res
    assert git(meta, "log", "-1", "--format=%an").strip() == "chassis"


def test_failed_commit_is_reported(meta: Path) -> None:
    (meta / ".git" / "HEAD.lock").touch()  # git refuses to move the branch
    res = MemoryStore(meta).write("topics/p.md", "- a fact [stated]\n")
    assert res["committed"] is False
    assert res["warning"].startswith("saved but not committed: ") and "lock" in res["warning"]


def test_condense_does_not_hide_a_failed_commit(meta: Path) -> None:
    (meta / ".git" / "HEAD.lock").touch()  # git refuses to move the branch
    res = MemoryStore(meta).write(
        "topics/big.md", "".join(f"- f{i} [stated]\n" for i in range(201))
    )
    assert res["warning"].startswith("saved but not committed: ")
    assert res["also"] == "condense"


def test_normalize_drops_slashes_meta_folder_and_memory_prefix(tmp_path: Path) -> None:
    meta = tmp_path / ".chassis"
    meta.mkdir()
    store = MemoryStore(meta, tmp_path / "lock")
    assert store.normalize("memory/areas/x.md") == "areas/x.md"
    assert store.normalize(".chassis/memory/todo.md") == "todo.md"
    assert store.normalize(".chassis/context/a.md") == "context/a.md"
    assert store.normalize("./areas/x.md") == "areas/x.md"
    assert store.normalize("areas/x.md") == "areas/x.md"
    assert store.normalize("memory\\areas\\x.md") == "areas/x.md"
    user = MemoryStore(
        tmp_path / "user", tmp_path / "lock", scope="user", memory_dir=tmp_path / "user"
    )
    assert user.normalize("memory/x.md") == "memory/x.md"
    for raw, wanted in (
        ("./memory/./MEMORY.md", "MEMORY.md"),
        (".chassis/memory/x.md", "x.md"),
        ("memory/memory/x.md", "x.md"),
        ("a//b.md", "a/b.md"),
    ):
        assert store.normalize(raw) == wanted
        assert store.normalize(store.normalize(raw)) == wanted


def test_memory_prefix_is_accepted_on_write_and_read(meta: Path) -> None:
    store = MemoryStore(meta)
    res = store.write("memory/areas/a.md", "## S\n- fact [stated]\n")
    assert res["path"] == "areas/a.md"
    read = store.read("memory/areas/a.md")
    assert read["path"] == "areas/a.md"


def test_write_and_append_lines_return_the_commit_sha(meta: Path) -> None:
    store = MemoryStore(meta)
    res = store.write("areas/a.md", "## S\n- a [stated]\n")
    assert res["sha"] == git(meta, "rev-parse", "HEAD").strip()
    codes, sha = store.append_lines([("areas/a.md", "- b [stated]", None)])
    assert codes == [None]
    assert sha == git(meta, "rev-parse", "HEAD").strip()


def test_append_lines_refuses_a_context_file_an_outside_edit_left_with_a_secret(
    tmp_path: Path,
) -> None:
    meta = tmp_path / "x-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "context").mkdir()
    (meta / "memory/MEMORY.md").write_text("# Index\n", encoding="utf-8", newline="\n")
    (meta / "context/conventions.md").write_text(
        "---\nname: conventions\ntype: reference\ndescription: c\nupdated: 2026-11-01\n---\n",
        encoding="utf-8",
        newline="\n",
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", ".")
    git(meta, "commit", "-qm", "init")
    before = commits(meta)
    with (meta / "context/conventions.md").open("a", encoding="utf-8") as handle:
        handle.write("- password: Sup3rSecretValue99\n")

    codes, sha = MemoryStore(meta, tmp_path / "lock").append_lines(
        [("context/conventions.md", "- A rule [stated]", None)]
    )

    assert codes == ["rejected:secret"] and sha is None
    assert commits(meta) == before


def test_append_lines_leaves_an_index_with_an_outside_secret_alone(tmp_path: Path) -> None:
    meta = tmp_path / "x-notes"
    (meta / "memory/areas").mkdir(parents=True)
    (meta / "memory/MEMORY.md").write_text(
        "| file | description | updated |\n|---|---|---|\n", encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", ".")
    git(meta, "commit", "-qm", "init")
    with (meta / "memory/MEMORY.md").open("a", encoding="utf-8") as handle:
        handle.write("- api_key: Sup3rSecretValue99\n")

    codes, sha = MemoryStore(meta, tmp_path / "lock").append_lines(
        [("areas/a.md", "- a [stated]", "")]
    )

    assert codes == [None] and sha == git(meta, "rev-parse", "HEAD").strip()
    changed = git(meta, "show", "--name-only", "--pretty=format:", "HEAD").split()
    assert changed == ["memory/areas/a.md"]
    assert "Sup3rSecretValue99" not in git(meta, "show", "HEAD:memory/MEMORY.md")
    assert "Sup3rSecretValue99" in (meta / "memory/MEMORY.md").read_text(encoding="utf-8")
    assert "M memory/MEMORY.md" in git(meta, "status", "--porcelain")


def test_index_never_lists_a_file_whose_description_holds_a_secret(tmp_path: Path) -> None:
    meta = tmp_path / "x-notes"
    (meta / "memory/topics").mkdir(parents=True)
    (meta / "memory/MEMORY.md").write_text(
        "| file | description | updated |\n|---|---|---|\n", encoding="utf-8", newline="\n"
    )
    bad = {
        "topics/secret.md": "api_key: Sup3rSecretValue99",
        "topics/blob.md": "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo0NTY3ODkw",
        "topics/safe.md": "A plain description",
    }
    for rel, description in bad.items():
        path = meta / "memory" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\nname: {path.stem}\ntype: reference\n"
            f"description: {description}\nupdated: 2026-11-01\n---\n- a [stated]\n",
            encoding="utf-8",
            newline="\n",
        )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", ".")
    git(meta, "commit", "-qm", "init")
    store = MemoryStore(meta, tmp_path / "lock")

    assert store.reindex() is True

    index = (meta / "memory/MEMORY.md").read_text(encoding="utf-8")
    assert "`topics/safe.md`" in index
    assert "`topics/secret.md`" not in index
    assert "`topics/blob.md`" not in index

    store.write("topics/fresh.md", "- fresh [stated]\n")

    index = (meta / "memory/MEMORY.md").read_text(encoding="utf-8")
    assert "`topics/fresh.md`" in index
    assert "`topics/secret.md`" not in index
    assert "`topics/blob.md`" not in index
