"""Memory store: versioned, filtered, git-committed access to ``<meta_dir>/memory``.

Plain module (no MCP imports) shared by the ``chassis-mem`` MCP server and other callers.
"""

from __future__ import annotations

import builtins
import difflib
import hashlib
import logging
import re
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from ..core import projectconf, safefs
from ..core.discovery import state_dir_for
from ..core.gitutil import GitFailed, git_commit, run_git
from ..core.pathutil import PathError, confine
from . import external, schema
from . import index as index_mod
from .context import CONTEXT_DIR
from .errors import StoreError
from .groups import group_of
from .history import LOCK_FILE, exclusive
from .parser import TAG_RE, split_frontmatter

#: Called with the store after each memory commit (the server sets it for ``push = "auto"``).
commit_listener: Callable[[MemoryStore], None] | None = None

log = logging.getLogger(__name__)


def notify_commit(store: MemoryStore) -> None:
    """Tell the listener that *store* got a commit (setup commits that skip the store call it)."""
    if commit_listener is not None:
        try:
            commit_listener(store)
        except Exception:  # a push schedule must never fail a write
            log.exception("memory commit listener failed")


def commit_settings(store: MemoryStore) -> None:
    """Commit ``chassis.toml`` under the memory lock, then tell the backup listener.

    ``GitFailed`` never fails the save: the file stays written and a later save commits it.
    """
    committed = False
    try:
        with exclusive(store.lock_path):
            committed = projectconf.commit_conf(store.meta_dir, "chassis: project settings")
    except GitFailed as exc:
        log.warning("%s: chassis.toml not committed: %s", store.meta_dir, exc)
    if committed:
        notify_commit(store)


WRITE_GROUPS = ("topics", "areas", "people", "_inbox", CONTEXT_DIR)
PROVENANCE_DIRS = ("topics", "areas", "people")
PROVENANCE_FILES = ("profile.md", "preferences.md", "project.md", "todo.md")
USER_FILES = ("profile.md", "preferences.md")
MAX_LINES = 200
INDEX_MAX_LINES = 60
SEARCH_LIMIT = 10
PROVENANCE_HINT = (
    "end each fact line with exactly one tag: [stated] (no date inside), [accepted YYYY-MM-DD] "
    "or (log:YYYY-MM-DD); any other date goes in the sentence"
)

SECRET_RE = re.compile(
    r"\bsk-[\w-]{6,}|\bAKIA[0-9A-Z]{4,}|\b(?:ghp|gho|ghs|github_pat|sk)_\w+"
    r"|\bxox[bp]-[\w-]+|-----BEGIN"
    r"|\bBearer\s+[\w.~+/-]{16,}"
    r"|(?i:\b(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|auth)\b)\s*[:=]\s*[\"']?(?=[^\s\"']*\d)[^\s\"']{8,}"
    # Without a digit, only when the value is one word that ends the line (or its tag follows):
    # "password: swordfish" is a secret, "token: short-lived JWT" is a sentence.
    r"|(?i:\b(?:pass(?:word|wd)?|passphrase|pwd|secret|token|api[_-]?key)\b)[\"'`]?\s*[:=]\s*"
    r"[\"'`]?(?!(?:string|number|boolean|integer|required|optional)\b)[^\s\"'`]{6,}[\"'`]?[.,;]?\s*(?:$|\[|\(log:)",
)
#: A long run of base64 characters, unless it is a path of lowercase words (``a/b/c/``): a real
#: blob of that length has capitals, digits and ``+`` all over, not segments that read as words.
BLOB_RE = re.compile(
    r"(?<![\w+/=-])(?!/?(?:[A-Z]?[a-z0-9_-]+/)+(?:[A-Z]?[a-z0-9_-]+)?(?![\w+/=-]))"
    r"[A-Za-z0-9+/]{32,}={0,2}(?![\w+/=-])"
)


def commit_trailers(trailers: dict[str, str]) -> str:
    """The trailer block of a commit message (blank line, ``Key: value`` lines); empty if none."""
    lines = [f"{k}: {' '.join(str(v).split())}" for k, v in trailers.items() if v]
    return "\n\n" + "\n".join(lines) if lines else ""


def version_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _has_secret(old: str, new: str) -> bool:
    return any(
        SECRET_RE.search(line) or BLOB_RE.search(line) for _, line in _changed_lines(old, new)
    )


def _is_fact(line: str) -> bool:
    return line.startswith("- ")


def _stamp_updated(text: str) -> str:
    """Set ``updated`` in the frontmatter to today; files without frontmatter are left alone."""
    meta, _, body_start = split_frontmatter(text)
    if not meta:
        return text
    lines = text.split("\n")
    close = body_start - 2
    stamp = f"updated: {date.today().isoformat()}"
    for i in range(1, close):
        if lines[i].startswith("updated:"):
            lines[i] = stamp
            break
    else:
        lines.insert(close, stamp)
    return "\n".join(lines)


def _changed_lines(old: str, new: str) -> list[tuple[int, str]]:
    """Lines of *new* (0-based index) that are new or modified relative to *old*."""
    new_lines = new.splitlines()
    matcher = difflib.SequenceMatcher(None, old.splitlines(), new_lines, autojunk=False)
    return [
        (j, new_lines[j])
        for tag, _, _, j1, j2 in matcher.get_opcodes()
        if tag in ("insert", "replace")
        for j in range(j1, j2)
    ]


def _edit_str_replace(old: str, args: dict[str, Any]) -> str:
    needle = args["old"]
    count = old.count(needle) if needle else 0
    if count == 0:
        raise StoreError("not_found")
    if count > 1:
        raise StoreError("ambiguous", matches=count)
    return old.replace(needle, args["new"], 1)


def _edit_append(old: str, args: dict[str, Any]) -> str:
    line: str = args["line"].strip()
    if not line or "\n" in line or "\r" in line:
        raise StoreError("bad_line")
    if not _is_fact(line):
        line = f"- {line}"
    section = args.get("section")
    if section is not None:
        return _append_to_section(old, line, str(section))
    return old.rstrip("\n") + "\n" + line + "\n" if old.strip() else line + "\n"


def _append_to_section(old: str, line: str, section: str) -> str:
    """Append *line* after the last non-empty line of ``## <section>`` (an empty one: under it)."""
    lines = old.splitlines()
    headings = [
        (index, text[3:].strip()) for index, text in enumerate(lines) if text.startswith("## ")
    ]
    wanted = section.strip().casefold()
    start = next((index for index, name in headings if name.casefold() == wanted), None)
    if start is None:
        raise StoreError("section_not_found", sections=[name for _, name in headings])
    end = next((index for index, _name in headings if index > start), len(lines))
    insert_at = start + 1
    for index in range(end - 1, start, -1):
        if lines[index].strip():
            insert_at = index + 1
            break
    lines.insert(insert_at, line)
    return "\n".join(lines) + "\n"


def _edit_forget(old: str, args: dict[str, Any]) -> str:
    match = args["line_match"]
    if not match:
        raise StoreError("not_found")
    lines = old.splitlines(keepends=True)
    found = [i for i, ln in enumerate(lines) if match in ln.rstrip("\r\n")]
    if not found:
        raise StoreError("not_found")
    if len(found) > 1:
        raise StoreError("ambiguous", matches=len(found))
    del lines[found[0]]
    return "".join(lines)


_EDITS = {"str_replace": _edit_str_replace, "append": _edit_append, "forget": _edit_forget}


class MemoryStore:
    """The memory of one scope: ``project`` (``<meta_dir>/memory``) or ``user`` (the repo root)."""

    def __init__(
        self,
        meta_dir: Path,
        lock_path: Path | None = None,
        *,
        scope: str = "project",
        memory_dir: Path | None = None,
        trailers: dict[str, str] | None = None,
    ) -> None:
        self.meta_dir = Path(meta_dir)
        self.scope = scope
        #: Who writes through this store (``Chassis-Session``, ``Chassis-Source``…), put in the
        #: body of every commit.
        self.trailers = dict(trailers or {})
        self.memory_dir = Path(memory_dir) if memory_dir is not None else self.meta_dir / "memory"
        self.lock_path = lock_path or state_dir_for(None, self.meta_dir) / LOCK_FILE

    @property
    def prefix(self) -> str:
        """Where memory files sit in the git repo (``memory/`` for a project, ``""`` for user)."""
        rel = self.memory_dir.resolve().relative_to(self.meta_dir.resolve()).as_posix()
        return "" if rel == "." else rel + "/"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Same lock as undo, so read-modify-write never interleaves."""
        with exclusive(self.lock_path):
            yield

    # ---- writes outside the store ----------------------------------------------

    @property
    def _external_specs(self) -> tuple[str, ...]:
        if self.scope == "user":
            return tuple(self.prefix + name for name in USER_FILES)
        return ("memory", CONTEXT_DIR)

    def _capture_locked(self) -> external.Captured:
        label = "memory[user]" if self.scope == "user" else "memory"
        return external.capture(
            self.meta_dir.resolve(),
            self._external_specs,
            label=label,
            strip="memory/" if self.scope == "project" else "",
            is_secret=_has_secret,
        )

    def capture_external(self) -> external.Captured:
        """Commit what changed under the memory paths without the store; refuse secrets."""
        with self._locked():
            return self._capture_locked()

    # ---- paths -------------------------------------------------------------------------

    def _is_context(self, rel: str) -> bool:
        """A path in the project's ``context/`` folder, which sits next to ``memory/``."""
        return self.scope == "project" and rel.replace("\\", "/").startswith(CONTEXT_DIR + "/")

    def normalize(self, path: str) -> str:
        """The store's path for *path*: ``\\`` -> ``/``, every ``.`` and empty part dropped, then
        each leading ``<meta folder>/`` and ``memory/`` dropped (project scope only for the last
        two); an absolute path is returned unchanged and refused later."""
        path = path.replace("\\", "/")
        if path.startswith("/"):
            return path
        path = "/".join(part for part in path.split("/") if part not in ("", "."))
        if self.scope == "project":
            folder = self.meta_dir.name + "/"
            while True:
                if path.startswith(folder):
                    path = path[len(folder) :]
                elif path.startswith("memory/"):
                    path = path[len("memory/") :]
                else:
                    break
        return path

    def _resolve(self, path: str, *, for_write: bool) -> tuple[Path, str]:
        if not isinstance(path, str) or not path:
            raise StoreError("bad_path")
        path = self.normalize(path)
        if not path:
            raise StoreError("bad_path")
        if ".." in path.split("/"):
            raise StoreError("bad_path")
        base = self.meta_dir if self._is_context(path) else self.memory_dir
        try:
            target = confine(base, path)
        except PathError as exc:
            raise StoreError("bad_path") from exc
        rel = target.relative_to(base.resolve()).as_posix()
        if not rel.endswith(".md"):
            raise StoreError("not_markdown")
        parts = rel.split("/")
        if for_write and self.scope == "user" and rel not in USER_FILES:
            raise StoreError("bad_path")
        if for_write and len(parts) > 1 and parts[0] not in WRITE_GROUPS:
            raise StoreError("bad_path")
        return target, rel

    def _read(self, path: str) -> tuple[Path, str, bytes]:
        target, rel = self._resolve(path, for_write=False)
        if not target.is_file():
            raise StoreError("not_found")
        return target, rel, target.read_bytes()

    # ---- read side ---------------------------------------------------------------------

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.memory_dir.is_dir():
            return out
        real = self.memory_dir.resolve()
        files = [(f, real) for f in sorted(real.rglob("*.md"))]
        context = self.meta_dir.resolve() / CONTEXT_DIR
        if self.scope == "project" and context.is_dir():
            files += [
                (f, self.meta_dir.resolve()) for f in sorted(context.rglob("*")) if f.is_file()
            ]
        for file, base in files:
            rel = file.relative_to(base).as_posix()
            group = group_of(rel)
            if group is None or not file.resolve().is_relative_to(base):
                continue
            data = file.read_bytes()
            meta, _, _ = split_frontmatter(data.decode("utf-8", errors="replace"))
            out.append(
                {
                    "path": rel,
                    "group": group,
                    "name": meta.get("name") or file.stem,
                    "description": meta.get("description", ""),
                    "updated": meta.get("updated", ""),
                    "type": meta.get("type", ""),
                    "size": len(data),
                    "version": version_of(data),
                }
            )
        return out

    def read(self, path: str) -> dict[str, Any]:
        _, rel, data = self._read(path)
        meta, body, _ = split_frontmatter(data.decode("utf-8", errors="replace"))
        return {"path": rel, "version": version_of(data), "frontmatter": meta, "body": body}

    def search(self, query: str, limit: int = SEARCH_LIMIT) -> builtins.list[dict[str, Any]]:
        tokens = [t for t in query.lower().split() if t]
        if not tokens or limit <= 0:
            return []
        hits: list[dict[str, Any]] = []
        for entry in self.list():
            base = self.meta_dir if self._is_context(entry["path"]) else self.memory_dir
            text = (base / entry["path"]).read_text(encoding="utf-8", errors="replace")
            meta, _, _ = split_frontmatter(text)
            candidates = [
                (0, f"name: {meta.get('name') or entry['name']}"),
                (0, f"description: {entry['description']}"),
            ]
            candidates += [(i, line) for i, line in enumerate(text.splitlines(), 1)]
            seen: set[tuple[int, str]] = set()
            for number, line in candidates:
                low = line.lower()
                if (number, line) in seen or not any(t in low for t in tokens):
                    continue
                seen.add((number, line))
                hits.append({"path": entry["path"], "line": number, "text": line})
                if len(hits) >= limit:
                    return hits
        return hits

    # ---- write side --------------------------------------------------------------------

    def _check_change(self, rel: str, old: str, new: str) -> None:
        """Reject secrets (frontmatter included) and untagged body facts among changed lines."""
        _, _, body_start = split_frontmatter(new)
        every = _changed_lines(old, new)
        for _, line in every:
            if SECRET_RE.search(line) or BLOB_RE.search(line):
                raise StoreError("rejected:secret")
        self._check_schema(rel, new)
        changed = [(i, ln) for i, ln in every if i + 1 >= body_start]
        if not (rel in PROVENANCE_FILES or rel.split("/")[0] in PROVENANCE_DIRS):
            return
        for _, line in changed:
            if _is_fact(line) and not TAG_RE.search(line):
                raise StoreError("rejected:no_provenance", hint=PROVENANCE_HINT)

    def _check_schema(self, rel: str, new: str) -> None:
        problems = schema.violations(self.scope, rel, new)
        if problems:
            raise StoreError("rejected:schema", detail=problems)

    def _existing(self, path: str, version: str | None) -> tuple[Path, str, str]:
        """Resolve an existing file and verify the version token; return its text."""
        target, rel = self._resolve(path, for_write=True)
        if not target.is_file():
            raise StoreError("not_found")
        data = target.read_bytes()
        current = version_of(data)
        if version != current:
            raise StoreError("conflict", version=current)
        try:
            return target, rel, data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise StoreError("bad_encoding") from exc

    def _commit(
        self,
        tool: str,
        target: Path,
        rel: str,
        text: str,
        confirmed: bool = False,
        trailers: dict[str, str] | None = None,
        also: tuple[Path, ...] = (),
    ) -> dict[str, Any]:
        committed, failure, sha = self._git_commit(tool, target, rel, confirmed, trailers, also)
        result: dict[str, Any] = {
            "path": rel,
            "version": version_of(text.encode("utf-8")),
            "committed": committed,
            "sha": sha,
        }
        if failure:
            result["warning"] = f"saved but not committed: {failure}"
        limit = INDEX_MAX_LINES if rel == "MEMORY.md" else MAX_LINES
        if len(text.splitlines()) > limit:
            # the not-committed warning is the one that must not be lost: condense then rides along
            result["also" if "warning" in result else "warning"] = "condense"
        return result

    def _store(self, target: Path, text: str) -> None:
        safefs.write_text(self.meta_dir, target, text)

    def _git_commit(
        self,
        tool: str,
        target: Path,
        rel: str,
        confirmed: bool = False,
        trailers: dict[str, str] | None = None,
        also: tuple[Path, ...] = (),
    ) -> tuple[bool, str | None, str | None]:
        """``(committed, why not, sha)``: the reason only when a repo exists and the commit failed;
        *sha* is ``None`` when nothing was committed."""
        base = self.meta_dir.resolve()
        specs = [p.relative_to(base).as_posix() for p in (target, *also)]
        if run_git(self.meta_dir, "rev-parse", "--git-dir") is None:
            return False, None, None
        if run_git(self.meta_dir, "add", "--", *specs) is None:
            return False, "git add failed", None
        # pathspec limits the commit to this file even if other changes are staged
        label = "memory[user]" if self.scope == "user" else "memory"
        message = f"{label}: {tool} {rel}" + (" (confirmed by user)" if confirmed else "")
        body = commit_trailers({**self.trailers, **(trailers or {})})
        try:
            git_commit(self.meta_dir, message + body, tuple(specs))
        except GitFailed as exc:
            return False, str(exc), None
        except (OSError, subprocess.SubprocessError) as exc:
            return False, type(exc).__name__, None
        sha = (run_git(self.meta_dir, "rev-parse", "HEAD") or "").strip() or None
        notify_commit(self)
        return True, None, sha

    # ---- operations --------------------------------------------------------------------
    # Each operation is planned first (resolve, version check, compute the new text, run every
    # rule) and then applied; ``preview`` stops after the plan, which is what user-scope
    # proposals use to give an agent the same feedback as a real write.

    def _plan(
        self, tool: str, path: str, args: dict[str, Any], version: str | None
    ) -> tuple[Path, str, str, str]:
        """``(target, rel, old_text, new_text)`` for *tool*, or a :class:`StoreError`."""
        if tool == "write":
            target, rel, old = self._for_write(path, version)
            new = _stamp_updated(args["content"])
        else:
            edit = _EDITS.get(tool)
            if edit is None:
                raise StoreError("bad_tool")
            if tool == "append" and version is None:
                resolved, _ = self._resolve(path, for_write=True)
                if resolved.is_file():
                    version = version_of(resolved.read_bytes())
            target, rel, old = self._existing(path, version)
            new = _stamp_updated(edit(old, args))
        self._check_change(rel, old, new)
        return target, rel, old, new

    def _for_write(self, path: str, version: str | None) -> tuple[Path, str, str]:
        """The target of a write: a new file needs no version, an existing one the current."""
        target, rel = self._resolve(path, for_write=True)
        if target.exists():
            if not target.is_file():
                raise StoreError("bad_path")
            current = version_of(target.read_bytes())
            if version != current:
                raise StoreError("conflict", version=current)
        elif version is not None:
            raise StoreError("not_found")
        old = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        return target, rel, old

    def preview(
        self, tool: str, path: str, args: dict[str, Any], version: str | None
    ) -> tuple[str, str, str]:
        """What *tool* would do: ``(rel, old_text, new_text)``; writes nothing."""
        with self._locked():
            _, rel, old, new = self._plan(tool, path, args, version)
            return rel, old, new

    def _refused(self, held: external.Captured, rel: str) -> bool:
        return self.prefix + rel in held.refused or (self._is_context(rel) and rel in held.refused)

    def apply(
        self,
        tool: str,
        path: str,
        args: dict[str, Any],
        version: str | None,
        *,
        confirmed: bool = False,
        trailers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        with self._locked():
            held = self._capture_locked()  # an outside edit goes in its own commit first
            target, rel, _, new = self._plan(tool, path, args, version)
            if self._refused(held, rel):
                raise StoreError("rejected:secret")
            self._store(target, new)
            also = self._sync_index(rel, new, held)
            return self._commit(tool, target, rel, new, confirmed, trailers, also)

    def append_lines(
        self,
        items: builtins.list[tuple[str, str, str | None]],
        *,
        trailers: dict[str, str] | None = None,
    ) -> tuple[builtins.list[str | None], str | None]:
        """Append each ``(path, line, head)`` and commit them all together.

        *head* is the front matter a missing file starts with (``None``: a missing file is an
        error). Every item meets the rules of a single write; one that fails is skipped and its
        error code comes back in its place (``None`` when done). The *sha* is the commit made,
        ``None`` for nothing written or a folder without git.
        """
        with self._locked():
            held = self._capture_locked()
            codes: builtins.list[str | None] = []
            written: builtins.list[Path] = []
            first = ""
            for path, line, head in items:
                try:
                    target, rel = self._resolve(path, for_write=True)
                    if target.is_file():
                        tool, args = "append", {"line": line}
                        version: str | None = version_of(target.read_bytes())
                    elif head is not None:
                        tool, args, version = "write", {"content": f"{head}- {line}\n"}, None
                    else:
                        raise StoreError("not_found")
                    target, rel, _, new = self._plan(tool, path, args, version)
                    if self._refused(held, rel):
                        raise StoreError("rejected:secret")
                    self._store(target, new)
                    written += [target, *self._sync_index(rel, new, held)]
                    first = first or rel
                    codes.append(None)
                except StoreError as exc:
                    codes.append(exc.code)
            if not written:
                return codes, None
            unique = list(dict.fromkeys(written))
            return codes, self._git_commit(
                "extract", unique[0], first, False, trailers, tuple(unique[1:])
            )[2]

    def _index_entries(self) -> builtins.list[dict[str, Any]]:
        """The entries ``MEMORY.md`` may list: markdown files whose description has no secret."""
        return [
            entry
            for entry in self.list()
            if entry["path"].endswith(".md")
            and not SECRET_RE.search(str(entry.get("description", "")))
            and not BLOB_RE.search(str(entry.get("description", "")))
        ]

    def _sync_index(self, rel: str, new: str, held: external.Captured) -> tuple[Path, ...]:
        """Keep ``MEMORY.md`` true after a write; the file changed, to commit."""
        path = self.memory_dir / index_mod.INDEX
        if (
            self.scope != "project"
            or rel == index_mod.INDEX
            or not path.is_file()
            or self._refused(held, index_mod.INDEX)
        ):
            return ()
        meta, _, _ = split_frontmatter(new)
        today = str(meta.get("updated") or date.today().isoformat())
        entries = self._index_entries()
        old = safefs.inside(self.meta_dir, path).read_text(encoding="utf-8")
        text = index_mod.sync(old, entries, self._exists, rel, today)
        if text == old:
            return ()
        self._store(path, text)
        return (path,)

    def reindex(self) -> bool:
        """Bring ``MEMORY.md`` in line with the files (rows for new files, none for gone ones);
        writes nothing and returns False when there is no index or nothing changes. The caller
        holds the memory lock."""
        if self.scope != "project":
            return False
        path = self.memory_dir / index_mod.INDEX
        if not path.is_file():
            return False
        entries = self._index_entries()
        old = safefs.inside(self.meta_dir, path).read_text(encoding="utf-8")
        text = index_mod.sync(old, entries, self._exists, None, date.today().isoformat())
        if text == old:
            return False
        self._store(path, text)
        return True

    def _exists(self, rel: str) -> bool:
        base = self.meta_dir if self._is_context(rel) else self.memory_dir
        return (base / rel).is_file()

    def write(
        self,
        path: str,
        content: str,
        version: str | None = None,
        *,
        confirmed: bool = False,
        trailers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self.apply(
            "write", path, {"content": content}, version, confirmed=confirmed, trailers=trailers
        )

    def str_replace(
        self, path: str, old: str, new: str, version: str, *, confirmed: bool = False
    ) -> dict[str, Any]:
        args = {"old": old, "new": new}
        return self.apply("str_replace", path, args, version, confirmed=confirmed)

    def append(
        self, path: str, line: str, version: str | None = None, *, confirmed: bool = False
    ) -> dict[str, Any]:
        return self.apply("append", path, {"line": line}, version, confirmed=confirmed)

    def forget(
        self, path: str, line_match: str, version: str, *, confirmed: bool = False
    ) -> dict[str, Any]:
        args = {"line_match": line_match}
        return self.apply("forget", path, args, version, confirmed=confirmed)
