"""Checkpoint gates: the real checks of a temp repo, in the worktree the agent made."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

import pytest

from chassis import instructions
from chassis.channels.errors import ChannelError
from chassis.channels.gates import GateError, GateService, spec_workplace
from chassis.channels.repository import ChannelStore
from chassis.channels.service import ChannelService
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import projectconf
from chassis.core.config import Settings
from chassis.core.projectconf import Check
from chassis.runs.registry import RunRegistry
from chassis.sessions.manager import SessionManager

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sessions"))
from fake_engine import FakeEngine  # noqa: E402

CONNECTIONS = """
[connections.deepseek]
label = "DeepSeek"
harness = "claude-code"
enabled = true
models = ["deepseek-v4-flash"]
default_model = "deepseek-v4-flash"
"""


class Env:
    def __init__(self, tmp_path: Path, checks: list[Check] | None = None) -> None:
        self.root = tmp_path / "project"
        self.meta = self.root / "demo-notes"
        self.meta.mkdir(parents=True)
        (self.meta / "chassis.toml").write_text(
            'name = "demo"\n\n[project]\nid = "test-chan-0005"\n', encoding="utf-8", newline="\n"
        )
        self.repo = self.root / "proj-be"
        self.repo.mkdir()
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "t")
        (self.repo / "app.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-qm", "init")
        specs = self.meta / "specs"
        specs.mkdir()
        self.spec = specs / "S-00001.md"
        self.spec.write_text(
            "# S-00001 — do it\n\n- Repos: proj-be\n- Branch: feature/S-00001-do-it\n",
            encoding="utf-8",
            newline="\n",
        )
        # The agent made its worktree on the spec's branch (the branch procedure); chassis finds it.
        self.worktree = self.root / ".wt" / "proj-be"
        _git(self.repo, "worktree", "add", "-q", "-b", "feature/S-00001-do-it", str(self.worktree))
        if checks is not None:
            projectconf.write(self.root, self.meta, checks=checks)
        connections = tmp_path / "connections.toml"
        connections.write_text(CONNECTIONS, encoding="utf-8", newline="\n")
        key_file = tmp_path / ".keys"
        key_file.write_text(
            "export GATEWAY_KEY=secret-value-0123456789\n", encoding="utf-8", newline="\n"
        )
        self.catalog = ConnectionCatalog(connections)
        self.fake = FakeEngine()
        settings = Settings(
            root=self.root,
            meta_dir=self.meta,
            state_dir=self.root / ".chassis",
            connections_file=connections,
        )
        self.registry = RunRegistry(settings.runs_dir)
        self.manager = SessionManager(
            registry=self.registry,
            catalog=self.catalog,
            cwd=self.root,
            engine=self.fake,
            meta_dir=self.meta,
        )
        self.gates = GateService(
            manager=self.manager,
            meta_dir=self.meta,
            runs_dir=self.registry.runs_dir,
        )

    async def worker(self) -> dict:
        summary = await self.manager.create(
            kind="worker",
            connection="deepseek",
            model="deepseek-v4-flash",
        )
        return summary.model_dump()


def py(code: str) -> str:
    """A check command that runs the same in sh and in cmd (Python, single quotes inside)."""
    return f'"{sys.executable}" -c "{code}"'


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


async def wait_idle(session) -> None:
    for _ in range(200):
        if not session.is_busy():
            return
        await asyncio.sleep(0.02)


def test_a_passing_gate_runs_in_the_worktree_and_appends_the_card(tmp_path: Path) -> None:
    env = Env(tmp_path, checks=[Check("proj-be", py("pass"))])

    async def scenario() -> None:
        worker = await env.worker()
        session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(session)
        gate = await env.gates.run(worker["run_id"], 1, "all green", "S-00001")
        assert gate["ok"] is True
        assert "skipped" not in gate
        command = gate["commands"][0]
        assert command["repo"] == "proj-be"
        assert command["exit_code"] == 0
        assert command["output_url"].endswith("/1/proj-be")
        events = [
            event for event in env.registry.events(worker["run_id"]) if event.type == "channel"
        ]
        assert any(
            (event.channel or {}).get("kind") == "gate"
            and (event.channel or {})["gate"]["ok"] is True
            for event in events
        )
        stored = env.gates.output(worker["run_id"], 1, "proj-be")
        assert stored is not None

    asyncio.run(scenario())


def test_a_failing_gate_reports_the_exit_code_and_the_last_line(tmp_path: Path) -> None:
    env = Env(
        tmp_path,
        checks=[
            Check("proj-be", py("pass")),
            Check("proj-be", py("print('3 failed, 10 passed'); raise SystemExit(3)")),
            Check("proj-other", "echo skipped"),
        ],
    )

    async def scenario() -> None:
        worker = await env.worker()
        session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(session)
        gate = await env.gates.run(worker["run_id"], 2, "second", "S-00001")
        assert gate["ok"] is False
        assert len(gate["commands"]) == 2  # proj-other is not in the spec's repos
        failed = gate["commands"][1]
        assert failed["exit_code"] == 3
        assert "3 failed, 10 passed" in failed["summary_line"]
        assert "proj-other" not in [item["repo"] for item in gate["commands"]]

    asyncio.run(scenario())


def test_a_timeout_kills_the_process_group(tmp_path: Path) -> None:
    env = Env(
        tmp_path,
        checks=[Check("proj-be", py("import time; time.sleep(5)"))],
    )
    env.gates = GateService(
        manager=env.manager,
        meta_dir=env.meta,
        runs_dir=env.registry.runs_dir,
        timeout_s=0.3,
    )

    async def scenario() -> None:
        worker = await env.worker()
        session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(session)
        started = time.monotonic()
        gate = await env.gates.run(worker["run_id"], 3, "timeout", "S-00001")
        assert gate["ok"] is False
        command = gate["commands"][0]
        assert command["timed_out"] is True
        assert command["exit_code"] is None
        assert "timed out" in command["summary_line"]
        assert time.monotonic() - started < 4

    asyncio.run(scenario())


def test_a_huge_output_is_capped_and_keeps_the_tail(tmp_path: Path) -> None:
    env = Env(
        tmp_path,
        checks=[Check("proj-be", py("print('x' * 2000000); print('THE_END')"))],
    )

    async def scenario() -> None:
        worker = await env.worker()
        session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(session)
        gate = await env.gates.run(worker["run_id"], 4, "huge", "S-00001")
        command = gate["commands"][0]
        assert command["truncated"] is True
        stored = env.gates.output(worker["run_id"], 4, "proj-be")
        assert stored is not None
        assert "truncated" in stored
        assert "THE_END" in stored
        assert len(stored) < 200_000

    asyncio.run(scenario())


def test_no_checks_is_not_a_failure(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario() -> None:
        worker = await env.worker()
        session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(session)
        gate = await env.gates.run(worker["run_id"], 1, "none", "S-00001")
        assert gate["ok"] is True
        assert gate["skipped"] == "no checks configured for these repos"
        assert gate["commands"] == []

    asyncio.run(scenario())


def test_only_a_worker_runs_a_gate(tmp_path: Path) -> None:
    env = Env(tmp_path, checks=[Check("proj-be", "true")])

    async def scenario() -> None:
        summary = await env.manager.create(
            kind="reasoning", connection="deepseek", model="deepseek-v4-flash"
        )
        with pytest.raises(GateError, match="only a worker"):
            await env.gates.run(summary.run_id, 1, "nope")

    asyncio.run(scenario())


def test_the_output_path_cannot_escape_the_gates_dir(tmp_path: Path) -> None:
    env = Env(tmp_path)
    assert env.gates.output("../../etc", 1, "passwd") is None
    assert env.gates.output("S-1", 1, "../../secret") is None


def test_the_gate_reaches_the_reasoning_session_over_its_channel(tmp_path: Path) -> None:
    env = Env(tmp_path, checks=[Check("proj-be", "true")])
    service = ChannelService(
        store=ChannelStore(env.root / ".chassis" / "channels.sqlite"),
        manager=env.manager,
        root=env.root,
        config_file=tmp_path / "config.toml",
    )
    env.manager.attach_channels(service)
    env.gates.attach_channels(service)

    async def scenario() -> None:
        reasoning = await env.manager.create(
            kind="reasoning", connection="deepseek", model="deepseek-v4-flash"
        )
        worker = await env.worker()
        worker_session = env.manager.maybe_get(worker["run_id"])
        await wait_idle(worker_session)
        await service.send_message(reasoning.run_id, worker["run_id"], "report here")
        await wait_idle(worker_session)
        # A paused channel still carries the gate result: it is chassis, not agent traffic.
        channel = service.store.channel_between(reasoning.run_id, worker["run_id"])
        assert channel is not None
        await service.pause(channel.id)
        before = service.store.get_channel(channel.id).auto_messages
        gate = await env.gates.run(worker["run_id"], 1, "green", "S-00001")
        assert gate["ok"] is True
        target_events = [
            event.channel
            for event in env.registry.events(reasoning.run_id)
            if event.type == "channel" and (event.channel or {}).get("kind") == "gate"
        ]
        assert target_events
        assert target_events[-1]["gate"]["ok"] is True
        assert target_events[-1]["status"] == "delivered"
        assert service.store.get_channel(channel.id).auto_messages == before

    asyncio.run(scenario())


def test_the_gate_runs_in_the_worktree_on_the_spec_branch_and_refuses_no_spec(
    tmp_path: Path,
) -> None:
    env = Env(
        tmp_path,
        checks=[Check("proj-be", py("import pathlib; print(pathlib.Path.cwd().resolve())"))],
    )

    async def scenario() -> None:
        worker = await env.worker()
        await wait_idle(env.manager.maybe_get(worker["run_id"]))
        gate = await env.gates.run(worker["run_id"], 1, "where", "S-00001.md")
        stored = env.gates.output(worker["run_id"], 1, "proj-be")
        assert gate["ok"] is True
        assert stored is not None and str(env.worktree.resolve()) in stored
        with pytest.raises(GateError, match="name your spec"):
            await env.gates.run(worker["run_id"], 2, "no spec")
        with pytest.raises(GateError, match="spec not found"):
            await env.gates.run(worker["run_id"], 3, "outside", "../chassis.toml")

    asyncio.run(scenario())


def test_spec_workplace_one_repo_is_its_worktree(tmp_path: Path) -> None:
    env = Env(tmp_path)
    info, workplace = spec_workplace(env.meta, env.root, "S-00001")
    assert info.heading == "S-00001 — do it"
    assert info.title == "do it"
    assert workplace.resolve() == env.worktree.resolve()


def test_spec_workplace_two_repos_is_their_common_folder_under_the_worktrees_folder(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)
    second = env.root / "proj-be2"
    second.mkdir()
    _git(second, "init", "-q")
    _git(second, "config", "user.email", "t@example.com")
    _git(second, "config", "user.name", "t")
    (second / "app.py").write_text("y = 2\n", encoding="utf-8", newline="\n")
    _git(second, "add", ".")
    _git(second, "commit", "-qm", "init")
    branch = "feature/S-00002-two"
    folder = instructions.worktrees_dir(env.root, env.meta) / "S-00002-two"
    folder.mkdir(parents=True)
    _git(env.repo, "worktree", "add", "-q", "-b", branch, str(folder / "proj-be"))
    _git(second, "worktree", "add", "-q", "-b", branch, str(folder / "proj-be2"))
    (env.meta / "specs" / "S-00002.md").write_text(
        "# S-00002 — two repos\n\n- Repos: proj-be, proj-be2\n- Branch: " + branch + "\n",
        encoding="utf-8",
        newline="\n",
    )
    info, workplace = spec_workplace(env.meta, env.root, "S-00002")
    assert info.heading == "S-00002 — two repos"
    assert workplace.resolve() == folder.resolve()


def test_spec_workplace_refuses_a_missing_checkout(tmp_path: Path) -> None:
    env = Env(tmp_path)
    (env.meta / "specs" / "S-00002.md").write_text(
        "# S-00002 — missing\n\n- Repos: proj-be\n- Branch: feature/S-00002-missing\n",
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(ChannelError, match="no checkout of proj-be on feature/S-00002-missing"):
        spec_workplace(env.meta, env.root, "S-00002")


def test_spec_workplace_refuses_the_project_root_as_checkout(tmp_path: Path) -> None:
    root = tmp_path / "single"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "app.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "init")
    branch = subprocess.run(
        ["git", "branch", "--show-current"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()
    meta = root / "meta"
    (meta / "specs").mkdir(parents=True)
    (meta / "specs" / "S-00003.md").write_text(
        f"# S-00003 — at root\n\n- Repos: .\n- Branch: {branch}\n",
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(ChannelError, match="create the worktree of S-00003 before delegating"):
        spec_workplace(meta, root, "S-00003")


def test_spec_workplace_refuses_an_unknown_spec(tmp_path: Path) -> None:
    env = Env(tmp_path)
    with pytest.raises(ChannelError, match="spec not found"):
        spec_workplace(env.meta, env.root, "S-99999")


class SingleRepoEnv:
    """A project whose root is the git repo itself."""

    def __init__(self, tmp_path: Path, checks: list[Check] | None = None) -> None:
        self.root = tmp_path / "acme-api"
        self.root.mkdir()
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        (self.root / "app.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-qm", "init")
        self.meta = self.root / "demo-notes"
        self.meta.mkdir()
        (self.meta / "chassis.toml").write_text(
            'name = "acme"\n\n[project]\nid = "test-chan-0007"\n',
            encoding="utf-8",
            newline="\n",
        )
        (self.meta / "specs").mkdir()
        self.worktrees = instructions.worktrees_dir(self.root, self.meta)
        if checks is not None:
            projectconf.write(self.root, self.meta, checks=checks)
        connections = tmp_path / "connections.toml"
        connections.write_text(CONNECTIONS, encoding="utf-8", newline="\n")
        key_file = tmp_path / ".keys"
        key_file.write_text(
            "export GATEWAY_KEY=secret-value-0123456789\n", encoding="utf-8", newline="\n"
        )
        self.registry = RunRegistry(
            Settings(
                root=self.root,
                meta_dir=self.meta,
                state_dir=self.root / ".chassis",
                connections_file=connections,
            ).runs_dir
        )
        self.manager = SessionManager(
            registry=self.registry,
            catalog=ConnectionCatalog(connections),
            cwd=self.root,
            engine=FakeEngine(),
            meta_dir=self.meta,
        )
        self.gates = GateService(
            manager=self.manager,
            meta_dir=self.meta,
            runs_dir=self.registry.runs_dir,
        )

    def spec(self, spec_id: str, repo: str) -> Path:
        branch = f"feature/{spec_id}-single"
        worktree = self.worktrees / f"{spec_id}-short" / "acme-api"
        worktree.parent.mkdir(parents=True, exist_ok=True)
        _git(
            self.root,
            "worktree",
            "add",
            "-q",
            "-b",
            branch,
            str(worktree),
        )
        path = self.meta / "specs" / f"{spec_id}.md"
        path.write_text(
            f"# {spec_id} — single repo\n\n- Repos: {repo}\n- Branch: {branch}\n",
            encoding="utf-8",
            newline="\n",
        )
        return worktree

    async def worker(self) -> dict:
        summary = await self.manager.create(
            kind="worker",
            connection="deepseek",
            model="deepseek-v4-flash",
        )
        return summary.model_dump()


def _repo_checks() -> list[Check]:
    return [Check("acme-api", py("import pathlib; print(pathlib.Path.cwd().resolve())"))]


def test_spec_workplace_finds_the_worktree_when_the_repo_is_named_like_the_root(
    tmp_path: Path,
) -> None:
    env = SingleRepoEnv(tmp_path)
    worktree = env.spec("S-00001", "acme-api")
    info, workplace = spec_workplace(env.meta, env.root, "S-00001")
    assert info.heading == "S-00001 — single repo"
    assert workplace.resolve() == worktree.resolve()


def test_spec_workplace_finds_the_worktree_when_the_repo_is_dot(tmp_path: Path) -> None:
    env = SingleRepoEnv(tmp_path)
    worktree = env.spec("S-00002", ".")
    _info, workplace = spec_workplace(env.meta, env.root, "S-00002")
    assert workplace.resolve() == worktree.resolve()


def test_the_checkpoint_finds_the_worktree_of_a_single_repo_project_root(
    tmp_path: Path,
) -> None:
    env = SingleRepoEnv(tmp_path, checks=_repo_checks())
    worktree = env.spec("S-00003", "acme-api")

    async def scenario() -> None:
        worker = await env.worker()
        await wait_idle(env.manager.maybe_get(worker["run_id"]))
        gate = await env.gates.run(worker["run_id"], 1, "where", "S-00003")
        stored = env.gates.output(worker["run_id"], 1, "acme-api")
        assert gate["ok"] is True
        assert stored is not None and str(worktree.resolve()) in stored

    asyncio.run(scenario())


@pytest.mark.parametrize("repo", ["../other", "/tmp/other"])
def test_spec_workplace_refuses_a_repo_outside_the_project(tmp_path: Path, repo: str) -> None:
    env = Env(tmp_path)
    (env.meta / "specs" / "S-00003.md").write_text(
        f"# S-00003 — outside\n\n- Repos: {repo}\n- Branch: feature/S-00003-outside\n",
        encoding="utf-8",
        newline="\n",
    )

    with pytest.raises(ChannelError):
        spec_workplace(env.meta, env.root, "S-00003")


def test_spec_workplace_refuses_a_repo_symlink_to_another_project(tmp_path: Path) -> None:
    env = Env(tmp_path)
    other = tmp_path / "other-project"
    other.mkdir()
    _git(other, "init", "-q")
    (env.root / "evil").symlink_to(other)
    (env.meta / "specs" / "S-00004.md").write_text(
        "# S-00004 — symlink\n\n- Repos: evil\n- Branch: feature/S-00004-symlink\n",
        encoding="utf-8",
        newline="\n",
    )

    with pytest.raises(ChannelError) as caught:
        spec_workplace(env.meta, env.root, "S-00004")

    assert str(caught.value) == (
        "evil of S-00004 is outside this project: a spec may only name the project's own repos"
    )


def test_spec_workplace_refuses_a_worktree_outside_the_project_and_worktrees_dir(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)
    branch = "feature/S-00005-elsewhere"
    elsewhere = tmp_path / "elsewhere-wt"
    _git(env.repo, "worktree", "add", "-q", "-b", branch, str(elsewhere))
    (env.meta / "specs" / "S-00005.md").write_text(
        f"# S-00005 — elsewhere\n\n- Repos: proj-be\n- Branch: {branch}\n",
        encoding="utf-8",
        newline="\n",
    )

    with pytest.raises(ChannelError) as caught:
        spec_workplace(env.meta, env.root, "S-00005")

    assert str(caught.value) == (
        "proj-be of S-00005 is outside this project: a spec may only name the project's own repos"
    )
