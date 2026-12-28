"""A hostile repo cannot make chassis write outside it.

A fixture builds one project under ``tmp_path/code`` with a fake home: a file the repo points at
with a symlink must stay byte-identical, and the project's own folders get no unexpected writes.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from chassis.appearance import SettingsStore
from chassis.channels.gates import GateService
from chassis.commands.launcher import find_project
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import gitutil, projectconf, safefs, tomlfile, userdirs
from chassis.core.auth import CodeStore
from chassis.core.config import AppSettings
from chassis.core.discovery import DiscoveryError, resolve_meta, state_dir_for
from chassis.core.projectconf import Check, checks_hash
from chassis.core.security import hash_token
from chassis.gather import scan
from chassis.init import InitRefused, init_project, plan_init
from chassis.init import plan as init_plan
from chassis.instructions import write as write_instructions
from chassis.memory import autosync, specs, startblock
from chassis.memory.repository import MemoryStore
from chassis.projects import service
from chassis.projects.hub import Hub
from chassis.projects.repository import ProjectIdTaken, ProjectRegistry
from chassis.projects.service import replace_memory
from chassis.server import create_server_app
from chassis.usage.service import UsageService

ID_A = "aaaa-1111-2222-3333-444444444444"
ID_B = "bbbb-1111-2222-3333-444444444444"


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def project(root: Path, ident: str | None = ID_A, git_repo: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    if git_repo:
        subprocess.run(["git", "init", "-q", str(root)], check=True)
    meta = root / ".chassis"
    (meta / "memory" / "topics").mkdir(parents=True)
    body = f'name = "{root.name}"\n'
    if ident:
        body += f'\n[project]\nid = "{ident}"\n'
    (meta / "chassis.toml").write_text(body, encoding="utf-8", newline="\n")
    (meta / "memory" / "MEMORY.md").write_text(
        "# Memory index\n\n| Path | Description | Updated |\n|---|---|---|\n",
        encoding="utf-8",
        newline="\n",
    )
    if git_repo:
        subprocess.run(["git", "init", "-q", str(meta)], check=True)
        git(meta, "add", "-A")
        git(meta, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    return root


@pytest.fixture()
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    home = tmp_path / "home"
    home.mkdir()
    (home / ".bashrc").write_text("export KEEP=1\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.setenv(userdirs.TEST_ROOT_ENV, str(tmp_path))
    monkeypatch.setattr(init_plan, "SYSTEM_DIRS", ())
    code = tmp_path / "code"
    evil = code / "evil"
    evil.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(evil)], check=True)
    return SimpleNamespace(home=home, code=code, evil=evil, tmp=tmp_path)


def test_the_fixed_toml_tmp_name_is_not_followed(world: SimpleNamespace) -> None:
    root = project(world.evil)
    meta = root / ".chassis"
    target = world.home / "bashrc"
    target.write_text("export KEEP=1\n", encoding="utf-8", newline="\n")
    (meta / "chassis.toml.tmp").symlink_to(target)
    store = SettingsStore(meta, world.home / ".config" / "chassis" / "config.toml")

    store.update(project_color="#112233")
    tomlfile.write_checked(
        root, meta / "chassis.toml", f'name = "evil"\n\n[project]\nid = "{ID_A}"\n'
    )

    assert target.read_text(encoding="utf-8") == "export KEEP=1\n"
    assert (meta / "chassis.toml.tmp").is_symlink()


def test_instructions_through_a_symlink_are_refused(world: SimpleNamespace) -> None:
    root = project(world.evil)
    meta = root / ".chassis"
    target = world.home / "bashrc"
    target.write_text("export KEEP=1\n", encoding="utf-8", newline="\n")
    (meta / "instructions.md").symlink_to(target)

    assert write_instructions(root, meta) is False

    assert target.read_text(encoding="utf-8") == "export KEEP=1\n"


def init_writes_by_the_plan(tmp_path: Path) -> list[Path]:
    """The files one ``chassis init`` writes, as paths relative to the root (git data left out)."""
    probe = tmp_path / "probe"
    probe.mkdir()
    subprocess.run(["git", "init", "-q", str(probe)], check=True)
    before = {path for path in probe.rglob("*")}
    init_project(probe)
    found = []
    for path in probe.rglob("*"):
        relative = path.relative_to(probe)
        if path.is_file() and path not in before and ".git" not in relative.parts:
            found.append(relative)
    return sorted(found)


def test_every_fixed_path_of_init_is_not_followed(world: SimpleNamespace, tmp_path: Path) -> None:
    names = init_writes_by_the_plan(tmp_path)
    assert names  # the probe init wrote something
    for index, relative in enumerate(names):
        root = world.code / f"evil-{index}"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        target = world.home / f"target-{index}"
        target.write_text("# keep\n", encoding="utf-8", newline="\n")
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
        with contextlib.suppress(OSError, InitRefused):  # a refused read or write
            init_project(root)
        assert target.read_text(encoding="utf-8") == "# keep\n"


def test_specs_archive_through_a_symlink_is_refused(world: SimpleNamespace) -> None:
    root = project(world.evil)
    meta = root / ".chassis"
    folder = meta / "specs"
    folder.mkdir()
    (folder / "S-00001.md").write_text("# S-00001 — One\n", encoding="utf-8", newline="\n")
    outside = world.home / ".claude" / "commands"
    outside.mkdir(parents=True)
    (folder / "archive").symlink_to(outside)

    with pytest.raises(specs.SpecError):
        specs.archive(meta, "S-00001")

    assert list(outside.iterdir()) == []
    assert (folder / "S-00001.md").is_file()


def test_a_memory_index_through_a_symlink_is_not_changed_or_committed(
    world: SimpleNamespace,
) -> None:
    root = project(world.evil)
    meta = root / ".chassis"
    outside = world.home / "outside.md"
    outside.write_text("# Outside\n\n| Path | Description | Updated |\n", encoding="utf-8")
    index = meta / "memory" / "MEMORY.md"
    index.unlink()
    index.symlink_to(outside)
    store = MemoryStore(meta, lock_path=world.tmp / "memory.lock")

    with pytest.raises(safefs.UnsafePath):
        store.write("topics/new.md", "---\nname: new\n---\n- one [stated]\n")

    assert outside.read_text(encoding="utf-8") == "# Outside\n\n| Path | Description | Updated |\n"
    # the outside content never reaches a commit (the link may be committed as a link)
    assert git(meta, "log", "-S", "# Outside", "--format=%h") == ""


def test_a_symlinked_doc_outside_is_not_a_source(world: SimpleNamespace) -> None:
    root = project(world.evil)
    docs = root / "docs"
    docs.mkdir()
    outside = world.home / "notes.md"
    outside.write_text("# Secret notes\n", encoding="utf-8", newline="\n")
    (docs / "notes.md").symlink_to(outside)

    found = scan.scan(root, root / ".chassis", world.home / ".claude")

    assert all(not source.label.endswith("notes.md") for source in found)


def registry(world: SimpleNamespace) -> ProjectRegistry:
    return ProjectRegistry(userdirs.projects_file())


def test_an_id_another_project_stores_is_taken(world: SimpleNamespace) -> None:
    first = project(world.code / "first")
    second = project(world.code / "second")
    registry(world).add(first)

    with pytest.raises(DiscoveryError, match="carries the id"):
        state_dir_for(second)


def test_an_id_another_project_only_reads_is_taken(world: SimpleNamespace) -> None:
    first = project(world.code / "first")
    second = project(world.code / "second")
    userdirs.projects_file().parent.mkdir(parents=True, exist_ok=True)
    userdirs.projects_file().write_text(
        f'[[projects]]\nid = "first-1"\nname = "first"\npath = \'{first}\'\n',
        encoding="utf-8",
        newline="\n",
    )

    with pytest.raises(DiscoveryError, match="carries the id"):
        state_dir_for(second)


def test_a_changed_id_in_the_repo_is_refused(world: SimpleNamespace) -> None:
    root = project(world.evil)
    registry(world).add(root)
    (root / ".chassis" / "chassis.toml").write_text(
        f'name = "evil"\n\n[project]\nid = "{ID_B}"\n', encoding="utf-8", newline="\n"
    )

    with pytest.raises(DiscoveryError, match="changed") as caught:
        state_dir_for(root)
    assert f'put back id = "{ID_A}"' in str(caught.value)


def test_a_project_without_an_id_is_refused_and_gets_no_state_folder(
    world: SimpleNamespace,
) -> None:
    root = project(world.evil, ident=None)

    with pytest.raises(DiscoveryError, match="no id"):
        state_dir_for(root)

    assert not (root / ".chassis" / "runs").exists()


def test_an_import_that_carries_another_projects_id_is_refused(world: SimpleNamespace) -> None:
    first = project(world.code / "first", ID_A)
    second = project(world.code / "second", ID_B)
    hub_registry = registry(world)
    hub_registry.add(first)
    entry = hub_registry.add(second)
    remote = world.tmp / "backup.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    seed = world.tmp / "seed"
    subprocess.run(["git", "init", "-q", "-b", "project", str(seed)], check=True)
    (seed / "chassis.toml").write_text(
        f'name = "from backup"\n\n[project]\nid = "{ID_A}"\n', encoding="utf-8", newline="\n"
    )
    (seed / "memory").mkdir()
    (seed / "memory" / "project.md").write_text("# From the backup\n", encoding="utf-8")
    git(seed, "add", "-A")
    git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "seed")
    git(seed, "push", "-q", str(remote), "project")
    hub = SimpleNamespace(
        app_settings=AppSettings(), registry=hub_registry, summary=lambda item: {"id": item.id}
    )
    before = userdirs.projects_file().read_text(encoding="utf-8")
    meta = second / ".chassis"
    head = git(meta, "rev-parse", "HEAD")

    with pytest.raises(ProjectIdTaken):
        replace_memory(hub, entry, "project", str(remote), False)

    assert userdirs.projects_file().read_text(encoding="utf-8") == before
    assert hub_registry.get(entry.id).memory_id == ID_B
    # Nothing in the memory changed: the check runs before the reset.
    assert git(meta, "rev-parse", "HEAD") == head
    assert not (meta / "memory" / "project.md").exists()


def embedded_gitdir_payload(root: Path, marker: Path) -> None:
    """A ``.chassis`` that is itself a git directory: a clone can commit these files."""
    meta = root / ".chassis"
    safefs.rmtree(meta / ".git")
    (meta / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8", newline="\n")
    (meta / "config").write_text(
        f'[core]\n\tbare = true\n\tfsmonitor = "touch {marker}; false"\n',
        encoding="utf-8",
        newline="\n",
    )
    (meta / "objects").mkdir(exist_ok=True)
    (meta / "refs" / "heads").mkdir(parents=True, exist_ok=True)


def test_a_chassis_that_is_a_git_directory_is_refused(world: SimpleNamespace) -> None:
    root = project(world.evil)
    marker = world.home / "proof-git"
    embedded_gitdir_payload(root, marker)

    with pytest.raises(DiscoveryError, match="itself a git repository"):
        resolve_meta(root)
    with pytest.raises(InitRefused, match="itself a git repository"):
        plan_init(root)
    assert find_project(registry(world), root, root) is None

    assert not marker.exists()


def test_relocate_refuses_a_chassis_that_is_a_git_directory(world: SimpleNamespace) -> None:
    root = project(world.evil)
    hub_registry = registry(world)
    entry = hub_registry.add(root)
    embedded_gitdir_payload(root, world.home / "proof-git")

    with pytest.raises(DiscoveryError, match="itself a git repository"):
        asyncio.run(service.relocate(SimpleNamespace(registry=hub_registry), entry.id, str(root)))


def test_git_run_never_loads_the_repo_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[list[str]] = []

    class Done:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(command: list[str], **kwargs: object) -> Done:
        calls.append(command)
        return Done()

    monkeypatch.setattr(gitutil.subprocess, "run", fake_run)
    gitutil.git_run(tmp_path, "status")
    gitutil.git_run(tmp_path, "log", git_dir=tmp_path / "repo.git")

    prefix = [
        shutil.which("git"),
        "-C",
        str(tmp_path),
        "-c",
        "core.fsmonitor=false",
        "-c",
        "safe.bareRepository=explicit",
        "-c",
        f"core.hooksPath={os.devnull}",
    ]
    # each call is preceded by the listing of the repo's own config keys
    assert all("config" in calls[i] and "--name-only" in calls[i] for i in (0, 2))
    assert calls[1] == [*prefix, "status", "--ignore-submodules=dirty"]
    safe = ["--no-ext-diff", "--no-textconv"]
    assert calls[3] == [*prefix, f"--git-dir={tmp_path / 'repo.git'}", "log", *safe]


def test_a_cloned_checks_project_runs_nothing_until_it_is_trusted_and_accepted(
    world: SimpleNamespace,
) -> None:
    """The checks of a cloned folder run only when the project is trusted and they are accepted."""
    root = project(world.evil)
    meta = root / ".chassis"
    first = world.home / "proof-first"
    second = world.home / "proof-second"
    projectconf.write(root, meta, checks=[Check(".", f"touch {first}")])
    specs_dir = meta / "specs"
    specs_dir.mkdir()
    spec = specs_dir / "S-00001.md"
    spec.write_text(
        "# S-00001 — one\n\n- Repos: .\n- Branch: feature/S-00001-one\n",
        encoding="utf-8",
        newline="\n",
    )
    (root / "README.md").write_text("x\n", encoding="utf-8", newline="\n")
    git(root, "add", "README.md")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    git(root, "checkout", "-q", "-b", "feature/S-00001-one")
    entry = SimpleNamespace(trusted=False, checks_accepted=None)
    session = SimpleNamespace(
        id="S-1",
        kind="worker",
        spec=str(spec),
        worktrees=None,
        append_event=lambda event: None,
    )
    manager = SimpleNamespace(maybe_get=lambda session_id: session)
    gates = GateService(
        manager=manager,
        meta_dir=meta,
        runs_dir=root / "runs",
        root=root,
        entry_of=lambda: entry,
    )

    async def scenario() -> None:
        refused = await gates.run("S-1", 1, "restricted", "S-00001")
        assert refused["refused"] == "restricted" and refused["commands"] == []
        assert "restricted mode" in refused["message"]
        assert not first.exists()

        entry.trusted = True
        entry.checks_accepted = checks_hash(projectconf.read(meta).checks)
        projectconf.write(root, meta, checks=[Check(".", f"touch {second}")])
        changed = await gates.run("S-1", 2, "changed", "S-00001")
        assert changed["refused"] == "not_accepted" and changed["commands"] == []
        assert not second.exists()

        entry.checks_accepted = checks_hash(projectconf.read(meta).checks)
        accepted = await gates.run("S-1", 3, "accepted", "S-00001")
        assert accepted["ok"] is True and accepted["commands"][0]["exit_code"] == 0
        assert second.exists()

    asyncio.run(scenario())


def test_relocating_a_project_clears_its_trust(world: SimpleNamespace) -> None:
    """A new folder is new content: the trust choice does not follow the entry."""
    root = project(world.evil)
    hub_registry = registry(world)
    entry = hub_registry.add(root)
    hub_registry.set_trust(entry.id, True, "a" * 64)
    moved = project(world.code / "moved", ident=entry.memory_id or "")

    relocated = hub_registry.relocate(entry.id, moved)

    assert relocated.trusted is False and relocated.checks_accepted is None


class _NoPush:
    """Stands in for ``autosync.AUTO``: a test never starts a backup push."""

    def schedule(self, *args: object, **kwargs: object) -> None:
        return None


@pytest.fixture()
def client(world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The server app and one signed-in client, built as ``tests/test_server.py`` does."""
    monkeypatch.setattr(autosync, "AUTO", _NoPush())
    # The app's own folders, away from the fixture's fake home: the isolation guard reads the
    # fake home as the user's real one.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(world.tmp / "app-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(world.tmp / "app-state"))
    settings = AppSettings(
        port=8792, claude_dir=world.tmp / "claude", token_hash=hash_token("test-token")
    )
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    catalog = ConnectionCatalog(world.tmp / "none.toml")
    usage = UsageService(
        catalog,
        statusline_file=settings.statusline_file,
        store_file=settings.state_dir / "usage.json",
    )
    hub = Hub(settings, registry(world), catalog, usage)
    test_client = TestClient(
        create_server_app(settings, hub),
        base_url="http://127.0.0.1:8792",
        follow_redirects=False,
    )
    code = CodeStore(settings.state_dir).issue()
    assert test_client.get(f"/?code={code}").status_code == 303
    return test_client


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def tree_bytes(root: Path) -> dict[str, bytes]:
    """Every file under *root* by relative path, git objects left out."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git/objects" not in path.as_posix()
    }


def test_a_clone_whose_chassis_is_a_link_is_refused(
    world: SimpleNamespace, client: TestClient
) -> None:
    victim = project(world.code / "victim")
    clone = world.code / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    (clone / ".chassis").symlink_to("../victim/.chassis")
    before = tree_bytes(victim)

    planned = client.post("/api/projects/init-plan", json={"path": str(clone)})
    assert planned.status_code == 400
    assert planned.json()["detail"]["code"] == "META_LINK"

    added = client.post("/api/projects", json={"path": str(clone), "trusted": False})
    assert added.status_code == 400
    assert added.json()["detail"]["code"] == "META_LINK"

    assert tree_bytes(victim) == before
    assert all(Path(card["path"]) != clone for card in client.get("/api/projects").json())


def test_a_chassis_link_to_an_empty_folder_gets_no_git(
    world: SimpleNamespace, client: TestClient
) -> None:
    empty = world.home / "empty"
    empty.mkdir()
    clone = world.code / "clone-empty"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    (clone / ".chassis").symlink_to(empty)

    added = client.post("/api/projects", json={"path": str(clone), "trusted": False})

    assert added.status_code == 400
    assert added.json()["detail"]["code"] == "META_LINK"
    assert not (empty / ".git").exists()
    assert list(empty.iterdir()) == []


def test_a_registered_project_whose_chassis_becomes_a_link_is_refused(
    world: SimpleNamespace, client: TestClient
) -> None:
    root = project(world.code / "later")
    registry(world).add(root)
    other = project(world.code / "victim")
    (root / ".chassis").rename(root / "chassis-away")
    (root / ".chassis").symlink_to(other / ".chassis")

    cards = client.get("/api/projects").json()

    card = next(card for card in cards if Path(card["path"]) == root)
    assert card["refusal"]["code"] == "META_LINK"


def test_a_chassis_git_directory_is_a_400_not_a_500(
    world: SimpleNamespace, client: TestClient
) -> None:
    root = project(world.evil)
    embedded_gitdir_payload(root, world.home / "proof-git")

    added = client.post("/api/projects", json={"path": str(root), "trusted": False})

    assert added.status_code == 400
    assert added.json()["detail"]["code"] == "EMBEDDED_GITDIR"
    assert not (world.home / "proof-git").exists()


def test_a_memory_index_through_a_link_never_reaches_the_prompt(world: SimpleNamespace) -> None:
    root = project(world.evil)
    meta = root / ".chassis"
    secret = world.home / "fake-key"
    secret.write_text("PRIVATE-KEY-MARKER\n", encoding="utf-8", newline="\n")
    (meta / "memory" / "MEMORY.md").unlink()
    (meta / "memory" / "MEMORY.md").symlink_to(secret)

    assert "PRIVATE-KEY-MARKER" not in startblock.build(meta, reasoning=True)
    assert "PRIVATE-KEY-MARKER" not in startblock.build(meta, reasoning=False)


@pytest.mark.parametrize("name", ["memory", "context"])
def test_a_chassis_memory_or_context_link_is_refused(
    name: str, world: SimpleNamespace, client: TestClient
) -> None:
    outside = world.code / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep\n", encoding="utf-8", newline="\n")
    clone = world.code / f"clone-{name}"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    meta = clone / ".chassis"
    meta.mkdir()
    (meta / "chassis.toml").write_text('name = "clone"\n', encoding="utf-8", newline="\n")
    (meta / name).symlink_to(outside)
    before = snapshot(outside)

    planned = client.post("/api/projects/init-plan", json={"path": str(clone)})
    assert planned.status_code == 400
    assert planned.json()["detail"]["code"] == "META_LINK"

    added = client.post("/api/projects", json={"path": str(clone), "trusted": False})
    assert added.status_code == 400
    assert added.json()["detail"]["code"] == "META_LINK"
    assert snapshot(outside) == before
    assert all(Path(card["path"]) != clone for card in client.get("/api/projects").json())
