"""Temporary projects shaped like real ones, a scripted model and a hash of every source file."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from extraction_helpers import ScriptedSession

from chassis.core.discovery import resolve_meta
from chassis.gather.service import GatherService
from chassis.memory.repository import MemoryStore
from chassis.memory.staging import StagingQueue
from chassis.memory.usermem import UserMemory

TODAY = "2026-11-14"


def write(path: Path, text: str = "text\n", *, binary: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(b"\x89PNG\0\0\0")
    else:
        path.write_text(text, encoding="utf-8", newline="\n")
    return path


def hash_tree(*bases: Path) -> dict[str, str]:
    """The hash of every file under *bases* (the sources: they must not change)."""
    return {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for base in bases
        for p in sorted(base.rglob("*"))
        if p.is_file() and ".git" not in p.parts and ".chassis" not in p.parts
    }


def acme(ws: Path) -> Path:
    """``ws/acme-workspace`` with a sibling ``acme-notes`` (old-context, ops, root-dir, history)."""
    root = ws / "acme-workspace"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    meta = ws / "acme-notes"
    write(root / "CLAUDE.md", "@../acme-notes\n")
    write(meta / "old-context" / "overview.md", "# Overview\nAcme tracks parcels.\n")
    write(meta / "old-context" / "architecture.md", "# Architecture\nA service and a worker.\n")
    write(meta / "old-context" / "ui-ux.md", "# UI\nCalm colours.\n")
    write(meta / "ops" / "deploy.md", "# Deploy\nRun the script.\n")
    write(meta / "root-dir" / "CLAUDE.md", "# copy of the root file\n")
    write(meta / "context-history" / "2026-01.md", "# old context\n")
    write(meta / "ops" / "chassis.toml", "[project]\n")  # a stray config file
    return root


def heap(ws: Path) -> Path:
    """``ws/demo-workspace`` with a sibling ``demo-notes`` (memory, knowledge, reviews, images)."""
    root = ws / "demo-workspace"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    meta = ws / "demo-notes"
    write(root / "CLAUDE.md", "@../demo-notes\n")
    write(meta / "memory" / "MEMORY.md", "# index\n")
    write(meta / "memory" / "decisions.md", "- chose ACP\n")
    write(meta / "knowledge" / "architecture.md", "# Architecture\nFastAPI daemon.\n")
    write(meta / "reviews" / "review-1.md", "# review\n")
    write(meta / "design" / "mock.png", binary=True)
    write(meta / "knowledge" / "ui-visual" / "index.html", "<html></html>\n")
    write(meta / "notes" / "old.bak" / "a.md", "# backup\n")
    (meta / "design" / "huge.png").write_bytes(b"\x89PNG\0" + b"0" * 2_000_001)
    (meta / "memory" / "data.bin").write_bytes(b"\0\1")
    write(meta / "root-dir" / "AGENTS.md", "# copy\n")
    write(meta / "specs" / "S-00001.md", "# S-00001\nDone work.\n")
    return root


def repo_only(ws: Path) -> Path:
    """A repo with only ``CLAUDE.md`` and ``.cursor/rules``."""
    root = ws / "solo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    write(root / "CLAUDE.md", "# Solo\nUse tabs.\n")
    write(root / ".cursor" / "rules" / "style.mdc", "Prefer small functions.\n")
    return root


def native_memory(claude: Path, project: Path, name: str = "user_notes.md") -> Path:
    from chassis.external.transcript import encode_root

    return write(
        claude / "projects" / encode_root(project.resolve()) / "memory" / name,
        "- the user likes short answers\n",
    )


def answer_for(prompt: str, roles: dict[str, tuple[str, str | None]] | None = None) -> str:
    """A classifier answer: the role named for a path found in the prompt, else ``architecture``."""
    import re

    roles = roles or {}
    entries = []
    for ident, path in re.findall(r'<chassis-data name="(s\d+)">\npath: ([^\n]*)', prompt):
        role, area = next((v for k, v in roles.items() if k in path), ("architecture", None))
        entries.append({"id": ident, "role": role, "area": area, "reason": f"because {role}"})
    return json.dumps({"sources": entries})


def conversion(body: str = "- a fact (log:2026-11-14)\n", description: str = "gathered") -> str:
    return json.dumps({"description": description, "body": body})


class PromptSession(ScriptedSession):
    """An engine session whose answer is a function of the prompt it is sent."""

    def __init__(self, seen: list[str], respond: Callable[[str], str]) -> None:
        super().__init__("")
        self._seen = seen
        self._respond = respond

    async def send(self, text: str, attachments: object = ()) -> None:
        del attachments
        self._seen.append(text)
        self.answer = self._respond(text)
        await super().send(text)


def default_respond(prompt: str) -> str:
    return answer_for(prompt) if "Context sorter" in prompt else conversion()


def make_service(
    root: Path,
    tmp: Path,
    respond: Callable[[str], str] = default_respond,
    *,
    model: bool = True,
) -> tuple[GatherService, list[str], StagingQueue, UserMemory]:
    """A service over *root* whose model answers with ``respond(prompt)`` (nothing is live)."""
    meta = resolve_meta(root) or root / ".chassis"
    state = tmp / "state"
    state.mkdir(exist_ok=True)
    staging = StagingQueue(state / "staging.sqlite")
    store = MemoryStore(meta, state / "memory.lock", trailers={"Chassis-Source": "ui"})
    user = UserMemory(tmp / "usermem", state)
    seen: list[str] = []

    async def open_engine(connection: str, model_name: str, cwd: Path) -> PromptSession:
        return PromptSession(seen, respond)

    service = GatherService(
        root=root,
        meta_dir=meta,
        state_dir=state,
        store=store,
        staging=staging,
        user=user,
        claude_dir=tmp / "claude",
        config_file=tmp / "config.toml",
        choose=(lambda _c, _m: ("conn", "model")) if model else (lambda _c, _m: None),
        open_engine=open_engine,
    )
    return service, seen, staging, user


def init_meta(root: Path) -> Path:
    """Run ``chassis init`` on *root* (the folder must be a git repo); the meta folder it made."""
    from chassis.init import init_project

    init_project(root)
    return root / ".chassis"
