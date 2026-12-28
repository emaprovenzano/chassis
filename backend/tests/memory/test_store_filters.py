"""MemoryStore secret/provenance filters, layering and dependency declaration."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from chassis.memory.repository import MemoryStore, StoreError, version_of

PROFILE = "- Works on Linux [stated]\n- Likes tests [accepted 2026-10-20]\n"


def git(meta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(meta), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def meta(tmp_path: Path) -> Path:
    meta = tmp_path / "x-notes"
    (meta / "memory").mkdir(parents=True)
    (meta / "memory" / "profile.md").write_text(PROFILE, encoding="utf-8", newline="\n")
    (meta / "chassis.toml").write_text(
        'name = "test"\n\n[project]\nid = "test-mem-filt01"\n', encoding="utf-8", newline="\n"
    )
    git(meta, "init", "-q")
    git(meta, "config", "user.email", "t@t")
    git(meta, "config", "user.name", "t")
    git(meta, "add", "-A")
    git(meta, "commit", "-qm", "init")
    return meta


def commits(meta: Path) -> int:
    return int(git(meta, "rev-list", "--count", "HEAD"))


def test_store_imports_without_fastapi() -> None:
    code = (
        "import sys; import chassis.memory.repository; "
        "bad = [m for m in sys.modules if m == 'fastapi' or m.startswith('fastapi.')]; "
        "sys.exit(1 if bad else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_mcp_declared_and_importable() -> None:
    from mcp.server.mcpserver import MCPServer  # noqa: F401

    pyproject = (Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert '"mcp>=' in pyproject


@pytest.mark.parametrize(
    "secret",
    [
        "sk_live_abcdef123456",
        "gho_abcdef123456",
        "ghs_abcdef123456",
        "github_pat_abcdef123456",
        "xoxb-1234-abcd",
        "xoxp-1234-abcd",
        "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
    ],
)
def test_secret_variants_rejected(meta: Path, secret: str) -> None:
    store = MemoryStore(meta)
    before, text = commits(meta), (meta / "memory/profile.md").read_text(encoding="utf-8")
    version = version_of(text.encode())
    calls = (
        lambda: store.write("topics/new.md", f"The token is {secret} [stated]\n"),
        lambda: store.append("profile.md", f"key {secret} [stated]", version),
        lambda: store.str_replace("profile.md", "Likes tests", f"Likes {secret}", version),
    )
    for call in calls:
        with pytest.raises(StoreError) as exc:
            call()
        assert exc.value.code == "rejected:secret"
    assert (meta / "memory/profile.md").read_text(encoding="utf-8") == text
    assert not (meta / "memory/topics/new.md").exists()
    assert commits(meta) == before


def test_split_fragment_secret_via_str_replace(meta: Path) -> None:
    store = MemoryStore(meta)
    path = meta / "memory/profile.md"
    path.write_text("- Key sk- [stated]\n", encoding="utf-8", newline="\n")
    git(meta, "commit", "-qam", "seed")
    before, version = commits(meta), version_of(path.read_bytes())
    with pytest.raises(StoreError) as exc:
        store.str_replace("profile.md", "sk- [stated]", "sk-abcdefgh1234 [stated]", version)
    assert exc.value.code == "rejected:secret"
    assert path.read_text(encoding="utf-8") == "- Key sk- [stated]\n"
    assert commits(meta) == before


def test_untagged_replacement_of_fact_rejected(meta: Path) -> None:
    store = MemoryStore(meta)
    path = meta / "memory/profile.md"
    before, version = commits(meta), version_of(path.read_bytes())
    with pytest.raises(StoreError) as exc:
        store.str_replace("profile.md", "Works on Linux [stated]", "Works on Mac", version)
    assert exc.value.code == "rejected:no_provenance"
    assert "[stated]" in exc.value.payload()["hint"]
    assert path.read_text(encoding="utf-8") == PROFILE
    assert commits(meta) == before


def test_legacy_untagged_lines_stay_editable(meta: Path) -> None:
    store = MemoryStore(meta)
    path = meta / "memory/profile.md"
    path.write_text("- Legacy untagged\n- Tagged [stated]\n", encoding="utf-8", newline="\n")
    version = version_of(path.read_bytes())
    res = store.str_replace("profile.md", "Tagged [stated]", "Retagged [stated]", version)
    assert res["committed"] is True
    assert path.read_text(encoding="utf-8") == "- Legacy untagged\n- Retagged [stated]\n"
