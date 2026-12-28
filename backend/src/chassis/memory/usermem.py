"""User memory: the user's own repo (``~/.config/chassis/memory/``) and its proposals.

An agent never changes this memory: a write with ``scope="user"`` becomes a proposal, and only
the user's Confirm applies it, through the store's normal write.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import userdirs
from ..core.gitutil import git_checked, git_commit, git_init
from . import schema
from .errors import StoreError
from .parser import TAG_RE
from .proposals import ProposalStore
from .repository import USER_FILES, MemoryStore, notify_commit, version_of

LOCK_NAME = "user-memory.lock"
INIT_COMMIT = "chassis: init user memory"
#: What the profile's first section says about the person, one tagged fact each: read back by
#: the app (prefill after a restore) and by every agent that reads ``profile.md``.
IDENTITY_LABELS = {"name": "Name", "language": "Interface language", "theme": "Interface theme"}
#: The default editor, under "Tools and accounts": it travels with the memory, so a backup brings
#: it to another machine. One executable, run as an argument list, never a shell.
EDITOR_LABEL = "Editor"
TOOLS_SECTIONS = ("Tools and accounts", "Strumenti e account")


class UserMemory:
    def __init__(self, directory: Path, state_dir: Path) -> None:
        self.directory = Path(directory)
        self.store = MemoryStore(
            self.directory,
            Path(state_dir) / LOCK_NAME,
            scope="user",
            memory_dir=self.directory,
            trailers={"Chassis-Source": "ui"},  # only the user's Confirm / editor writes here
        )
        self.proposals = ProposalStore(Path(state_dir) / "user-proposals.sqlite")

    @classmethod
    def default(cls) -> UserMemory:
        return cls(userdirs.user_memory_dir(), userdirs.state_dir())

    # -- the repo ----------------------------------------------------------

    def exists(self) -> bool:
        return all((self.directory / name).is_file() for name in USER_FILES)

    def ensure(self) -> bool:
        """Create the repo with the two fixed files when missing; True when it created anything."""
        missing = [name for name in USER_FILES if not (self.directory / name).is_file()]
        has_git = (self.directory / ".git").exists()
        if not missing and has_git:
            return False
        self.directory.mkdir(parents=True, exist_ok=True)
        fresh = not has_git
        if fresh:
            git_init(self.directory)
        for name in missing:
            (self.directory / name).write_text(
                schema.template("user", name), encoding="utf-8", newline="\n"
            )
        git_checked(self.directory, "add", "--", *USER_FILES)
        git_commit(self.directory, INIT_COMMIT if fresh else "chassis: restore user memory files")
        notify_commit(self.store)
        return True

    # -- name, language and theme ------------------------------------------

    def identity(self) -> dict[str, str | None]:
        """The name, language and theme kept in ``profile.md`` (``None`` for each one missing)."""
        found: dict[str, str | None] = dict.fromkeys(IDENTITY_LABELS)
        if not self.exists():
            return found
        for line in (self.directory / "profile.md").read_text(encoding="utf-8").splitlines():
            for key, label in IDENTITY_LABELS.items():
                if line.startswith(f"- {label}: "):
                    found[key] = TAG_RE.sub("", line[len(label) + 4 :]).strip() or None
        return found

    def set_identity(self, values: dict[str, str]) -> None:
        """Write the given name, language and theme into ``profile.md``: one commit, none when
        nothing changes. ``StoreError`` when the memory refuses the text."""
        text = (self.directory / "profile.md").read_text(encoding="utf-8")
        lines = text.split("\n")
        for key, value in reversed(values.items()):  # inserted one by one: Name ends up first
            label = IDENTITY_LABELS[key]
            fact = f"- {label}: {' '.join(value.split())} [stated]"
            at = next((i for i, line in enumerate(lines) if line.startswith(f"- {label}: ")), None)
            if at is not None:
                lines[at] = fact
            else:  # the first section (Identity) starts after the first heading
                first = next(i for i, line in enumerate(lines) if line.startswith("## "))
                lines.insert(first + 1, fact)
        new = "\n".join(lines)
        if new != text:
            self.store.write("profile.md", new, version_of(text.encode("utf-8")))

    def default_editor(self) -> str | None:
        """The editor kept under "Tools and accounts"; ``None`` when the memory names none."""
        if not self.exists():
            return None
        for line in (self.directory / "profile.md").read_text(encoding="utf-8").splitlines():
            if line.startswith(f"- {EDITOR_LABEL}: "):
                return TAG_RE.sub("", line[len(EDITOR_LABEL) + 4 :]).strip() or None
        return None

    def set_default_editor(self, value: str) -> None:
        """Write (or clear) the default editor in ``profile.md``; one commit at most."""
        text = (self.directory / "profile.md").read_text(encoding="utf-8")
        lines = text.split("\n")
        command = " ".join(value.split())
        fact = f"- {EDITOR_LABEL}: {command} [stated]"
        at = next(
            (i for i, line in enumerate(lines) if line.startswith(f"- {EDITOR_LABEL}: ")), None
        )
        if at is not None:
            if command:
                lines[at] = fact
            else:
                lines.pop(at)
        elif command:
            section = next(
                (
                    i
                    for i, line in enumerate(lines)
                    if line.startswith("## ") and line[3:].strip() in TOOLS_SECTIONS
                ),
                None,
            )
            if section is None:
                # An older profile without that section: the fact goes with the last one, which
                # keeps the file's headings as they are (the schema accepts no new section).
                section = max(
                    (i for i, line in enumerate(lines) if line.startswith("## ")),
                    default=len(lines),
                )
            lines.insert(section + 1, fact)
        new = "\n".join(lines)
        if new != text:
            self.store.write("profile.md", new, version_of(text.encode("utf-8")))

    # -- proposals ---------------------------------------------------------

    def propose(
        self,
        tool: str,
        path: str,
        args: dict[str, Any],
        version: str | None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Check the change exactly like a write would, then queue it. Changes no file."""
        if not self.exists():
            raise StoreError("not_found")
        rel, before, after = self.store.preview(tool, path, args, version)
        base = version_of(before.encode("utf-8")) if before else None
        proposal_id = self.proposals.add(tool, rel, args, base, before, after, session_id)
        return {"status": "proposed", "id": proposal_id}

    def pending(self) -> list[dict[str, Any]]:
        """Pending proposals; ``stale`` when the file changed since they were made."""
        out = []
        for row in self.proposals.list("pending"):
            current = self._version(row["path"])
            out.append({**row, "stale": row["base_version"] != current})
        return out

    def confirm(self, proposal_id: int) -> dict[str, Any]:
        row = self.proposals.get(proposal_id)
        if row is None or row["status"] != "pending":
            raise StoreError("not_found")
        if row["base_version"] != self._version(row["path"]):
            self.proposals.resolve(proposal_id, "stale")
            raise StoreError("stale", version=self._version(row["path"]))
        try:
            result = self.store.apply(
                row["tool"], row["path"], row["args"], row["base_version"], confirmed=True
            )
        except StoreError as exc:
            if exc.code == "conflict":
                self.proposals.resolve(proposal_id, "stale")
            raise
        self.proposals.resolve(proposal_id, "applied")
        return result

    def reject(self, proposal_id: int) -> None:
        row = self.proposals.get(proposal_id)
        if row is None or row["status"] != "pending":
            raise StoreError("not_found")
        self.proposals.resolve(proposal_id, "rejected")

    def _version(self, rel: str) -> str | None:
        try:
            return version_of((self.directory / rel).read_bytes())
        except OSError:
            return None
