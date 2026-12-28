"""Memory backup: one git repository (or one ``.bundle`` file) holding every memory.

Branch ``user`` is the user memory, ``project/<project id>`` each project's memory. A store pushes
its branch to the remote ``chassis-backup`` through the same ``sync`` code as ``origin`` (never
forced, never dropped); a project's own ``origin`` keeps working beside it. Nothing here overwrites
an existing memory: a restore goes only into an empty folder.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..core import atomic, discovery, safefs, tomlfile, userdirs
from ..core.gitutil import GitFailed, git_commit, git_run, run_git
from ..core.procs import resolve_executable
from . import history, sync
from .parser import split_frontmatter
from .repository import USER_FILES
from .usermem import IDENTITY_LABELS, UserMemory

BACKUP_REMOTE = "chassis-backup"
USER_BRANCH = "user"
PROJECT_PREFIX = "project/"
BUNDLE_NAME = "chassis-memory.bundle"
STATE_FILE = "memory-backup.json"
GIT_TIMEOUT = 120

_CREDENTIALS = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/@\s]+:[^/@\s]*@")
_USERINFO = re.compile(r"(?<=://)[^/@\s]*@")
_state_lock = threading.Lock()


class BackupError(Exception):
    """A backup, listing or restore that cannot be done; the text is for the person."""


class MemoryHasContent(BackupError):
    """A memory holds content of its own: replacing it needs the person's confirmation."""


@dataclass(frozen=True)
class Store:
    """One memory repo and the branch it has in the backup."""

    branch: str
    directory: Path
    lock_path: Path | None
    name: str


def state_of(settings: Any) -> Path:
    """The machine state folder of the server's app settings."""
    return Path(settings.state_dir) if settings.state_dir else userdirs.state_dir()


def project_branch(project_id: str) -> str:
    return f"{PROJECT_PREFIX}{project_id}"


def scrub(text: str) -> str:
    """*text* without the user info of any URL in it (no credential reaches a message)."""
    return _USERINFO.sub("", text)


def check_url(url: str) -> None:
    """Refuse a URL that carries a password: chassis never stores credentials."""
    if url.strip().startswith("-"):
        raise BackupError("not a repository address or file")
    if _CREDENTIALS.match(url.strip()):
        raise BackupError("the address must not contain a password: use ssh or a credential helper")


CHECK_TIMEOUT = 15
#: What git or ssh says when a repository cannot be reached, by reason; the first match wins.
_REASONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("host_key", ("host key verification failed",)),
    (
        "auth",
        (
            "permission denied",
            "authentication failed",
            "could not read username",
            "could not read password",
            "terminal prompts disabled",
            "access denied",
            "returned error: 403",
        ),
    ),
    ("unreachable", (
        "could not resolve host",
        "connection refused",
        "failed to connect",
        "couldn't connect",
        "timed out",
        "network is unreachable",
        "no route to host",
        "connection reset",
        "unable to connect",
        "name or service not known",
    )),
    ("not_found", ("not found", "does not appear to be a git repository", "does not exist")),
)  # fmt: skip


def reason_of(stderr: str) -> str:
    """``host_key``, ``auth``, ``unreachable``, ``not_found`` or ``failed`` from git's message."""
    text = stderr.lower()
    for reason, needles in _REASONS:
        if any(needle in text for needle in needles):
            return reason
    return "failed"


def check_reachable(url: str) -> dict[str, Any]:
    """Can the server machine read the repository at *url* with the user's own git login?

    ``git ls-remote`` with no prompt and ssh in batch mode (it never asks, never hangs). An empty
    repository answers with no refs and counts as reachable. Returns ``{"ok": True}`` or
    ``{"ok": False, "reason": ...}`` (``invalid``, ``timeout``, or what ``reason_of`` says).
    """
    target = url.strip()
    try:
        check_url(target)
    except BackupError:
        return {"ok": False, "reason": "invalid"}
    env = sync.no_prompt_env()
    env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o ConnectTimeout=10"
    try:
        result = git_run(
            Path(tempfile.gettempdir()), "ls-remote", "--", target, timeout=CHECK_TIMEOUT, env=env
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "timeout"}
    except (OSError, subprocess.SubprocessError):
        return {"ok": False, "reason": "failed"}
    if result.returncode == 0:
        return {"ok": True}
    return {"ok": False, "reason": reason_of(result.stderr)}


def ssh_key_present() -> bool:
    """Whether this machine has an SSH key to offer: a key pair in ``~/.ssh`` or an agent with keys.

    Presence only: no key content is read, nothing is printed.
    """
    ssh_dir = Path.home() / ".ssh"
    try:
        if any(
            (ssh_dir / f"{private.name}.pub").is_file()
            for private in ssh_dir.glob("id_*")
            if private.suffix != ".pub"
        ):
            return True
    except OSError:
        pass
    try:
        listed = subprocess.run(  # noqa: S603 - fixed command, no input
            [resolve_executable("ssh-add"), "-l"],
            capture_output=True,
            timeout=5,
            check=False,  # noqa: S607
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return listed.returncode == 0


def stores(user: UserMemory, entries: Iterable[Any]) -> list[Store]:
    """The user memory and the memory of every registered project that has an id and a repo."""
    found: list[Store] = []
    if (user.directory / ".git").exists():
        found.append(Store(USER_BRANCH, user.directory, user.store.lock_path, "user"))
    for entry in entries:
        try:
            meta = discovery.resolve_meta(entry.path)
        except discovery.DiscoveryError:
            continue
        ident = discovery.project_id(entry.path)
        if meta is None or ident is None or not (meta / ".git").exists():
            continue
        lock = discovery.state_dir_for(entry.path, meta) / history.LOCK_FILE
        found.append(Store(project_branch(ident), meta, lock, entry.name))
    return found


def branch_of(scope: str, meta: Path) -> str | None:
    """The backup branch of a memory repo by its scope, or ``None`` for a project without an id."""
    if scope == "user":
        return USER_BRANCH
    ident = discovery.project_id(meta.resolve().parent)
    return None if ident is None else project_branch(ident)


def attach(items: Iterable[Store], url: str) -> None:
    """Point every store's ``chassis-backup`` remote at *url* (removed when it is empty)."""
    for item in items:
        sync.set_remote(item.directory, url, BACKUP_REMOTE)


def push_all(
    items: Iterable[Store], url: str, state_dir: Path | None = None
) -> list[dict[str, Any]]:
    """Push every store to its branch; one row each: ``branch``, ``name``, ``ok``, ``error``."""
    rows = []
    attach(items, url)
    for item in items:
        result = sync.push(item.directory, item.lock_path, BACKUP_REMOTE, item.branch)
        if result["ok"] and state_dir is not None:
            record_push(state_dir, item.branch)
        error = scrub(str(result.get("error") or "")) or None
        rows.append({"branch": item.branch, "name": item.name, "ok": result["ok"], "error": error})
    return rows


# --- machine state: last push per branch, projects waiting for their folder ---


def _read(state_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((state_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(state_dir: Path, data: dict[str, Any]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    target = state_dir / STATE_FILE
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    atomic.replace(temp, target)


def record_push(state_dir: Path, branch: str, when: str | None = None) -> None:
    with _state_lock:
        data = _read(state_dir)
        saved = when or datetime.now(UTC).isoformat(timespec="seconds")
        data.setdefault("pushed", {})[branch] = saved
        _write(state_dir, data)


def last_pushes(state_dir: Path) -> dict[str, str]:
    pushed = _read(state_dir).get("pushed")
    return dict(pushed) if isinstance(pushed, dict) else {}


def restorables(state_dir: Path) -> list[dict[str, str]]:
    """Projects whose memory came back from a backup: ``id``, ``name``, ``source``."""
    found = _read(state_dir).get("restorable")
    return [dict(v, id=k) for k, v in found.items()] if isinstance(found, dict) else []


def add_restorable(state_dir: Path, ident: str, name: str, source: str) -> None:
    with _state_lock:
        data = _read(state_dir)
        data.setdefault("restorable", {})[ident] = {"name": name, "source": source}
        _write(state_dir, data)


# --- choosing and importing a memory ---


# --- the backup file ---


def export_bundle(items: Iterable[Store], target: Path) -> list[str]:
    """Write every store as its branch into one ``.bundle`` at *target* (atomically)."""
    branches: list[str] = []
    work = Path(tempfile.mkdtemp(prefix="chassis-export-"))
    try:
        bare = work / "repo.git"
        _git(work, "init", "-q", "--bare", str(bare))
        for item in items:
            if run_git(item.directory, "rev-parse", "--verify", "--quiet", "HEAD") is None:
                continue  # no commit yet
            _git(item.directory, "push", "-q", str(bare), f"HEAD:refs/heads/{item.branch}")
            branches.append(item.branch)
        if not branches:
            raise BackupError("there is no memory to export")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.unlink(missing_ok=True)
        _git(bare, "bundle", "create", "-q", str(temp), "--all", git_dir=bare)
        atomic.replace(temp, target)
    finally:
        safefs.rmtree(work, ignore_errors=True)
    return branches


def write_local_copy(items: list[Store], folder: Path) -> str | None:
    """The ``backup_dir`` copy; the error text when it could not be written."""
    try:
        export_bundle(items, folder / BUNDLE_NAME)
    except (BackupError, OSError) as exc:
        return scrub(str(exc))
    return None


# --- what a backup holds ---


def _git(directory: Path, *args: str, git_dir: Path | None = None) -> str:
    try:
        result = git_run(
            directory, *args, timeout=GIT_TIMEOUT, env=sync.no_prompt_env(), git_dir=git_dir
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BackupError(type(exc).__name__) from None
    if result.returncode != 0:
        raise BackupError(scrub((result.stderr or "git failed").strip()[-300:]))
    return result.stdout


def _is_file(source: str) -> bool:
    return Path(source).expanduser().is_file()


def _fetch_heads(source: str, bare: Path) -> None:
    """Every branch of *source* (a git address, a folder or a bundle file) into *bare*."""
    target = str(Path(source).expanduser()) if _is_file(source) else source.strip()
    check_url(target)
    _git(bare, "fetch", "-q", "--", target, "+refs/heads/*:refs/heads/*", git_dir=bare)


def list_backups(source: str, user: UserMemory | None = None) -> list[dict[str, Any]]:
    """The memories in *source*: ``branch``, ``kind``, ``id``, ``name``, ``updated`` (ISO).

    With *user*, the user row also says whether the memory here already has content (the restore
    asks for a confirmation before replacing that one).
    """
    if not source.strip():
        raise BackupError("no address or file")
    work = Path(tempfile.mkdtemp(prefix="chassis-list-"))
    try:
        bare = work / "repo.git"
        _git(work, "init", "-q", "--bare", str(bare))
        _fetch_heads(source, bare)
        names = _git(
            bare, "for-each-ref", "--format=%(refname:short)", "refs/heads", git_dir=bare
        ).split()
        rows: list[dict[str, Any]] = []
        for branch in sorted(names, key=lambda b: (b != USER_BRANCH, b)):
            if branch != USER_BRANCH and not branch.startswith(PROJECT_PREFIX):
                continue  # a branch chassis did not make (an old `main`)
            updated = _git(bare, "log", "-1", "--format=%cI", branch, git_dir=bare).strip()
            if branch == USER_BRANCH:
                row: dict[str, Any] = {
                    "branch": branch,
                    "kind": "user",
                    "id": "",
                    "name": "",
                    "updated": updated,
                }
                if user is not None:
                    row["has_content"] = user_has_content(user)
                rows.append(row)
                continue
            ident = branch.removeprefix(PROJECT_PREFIX)
            rows.append(
                {
                    "branch": branch,
                    "kind": "project",
                    "id": ident,
                    "name": _name_in(bare, branch) or ident,
                    "updated": updated,
                }
            )
        return rows
    finally:
        safefs.rmtree(work, ignore_errors=True)


def _name_in(bare: Path, branch: str) -> str:
    try:
        text = _git(bare, "show", f"{branch}:chassis.toml", git_dir=bare)
        name = tomllib.loads(text).get("name")
    except (BackupError, tomllib.TOMLDecodeError):
        return ""
    return name.strip() if isinstance(name, str) else ""


# --- restore ---


def _empty(folder: Path) -> bool:
    return not folder.exists() or (folder.is_dir() and not any(folder.iterdir()))


def _tracking_ref(branch: str) -> str:
    return f"refs/remotes/{BACKUP_REMOTE}/{branch}"


def _fetch_branch(folder: Path, target: str, branch: str) -> str:
    """Fetch *branch* from *target* and leave its remote-tracking ref; returns that ref.

    Forced: the ref may point at another backup's unrelated history (a second restore, a project
    imported from elsewhere), and a restore takes the new one, never a non-fast-forward refusal.
    """
    tracking = _tracking_ref(branch)
    _git(folder, "fetch", "-q", "--", target, f"+refs/heads/{branch}:{tracking}")
    if sync.has_links(folder, tracking):
        raise BackupError(sync.LINKS_ERROR)
    return tracking


def _imported_id(meta: Path, tracking: str) -> str:
    """The ``[project] id`` of the fetched memory, before anything in *meta* changes."""
    try:
        text = _git(meta, "show", f"{tracking}:chassis.toml")
        data = tomllib.loads(text)
    except (BackupError, tomllib.TOMLDecodeError):
        raise BackupError("the imported memory has no project id") from None
    project = data.get("project")
    ident = project.get("id") if isinstance(project, dict) else None
    if not isinstance(ident, str) or not ident:
        raise BackupError("the imported memory has no project id")
    return ident


def _set_backup_remote(folder: Path, source: str, target: str) -> None:
    """An address becomes the backup remote, so the tracking ref is a real upstream."""
    if not _is_file(source):
        sync.set_remote(folder, target, BACKUP_REMOTE)


def _saved_at(state_dir: Path | None, folder: Path, branch: str, tracking: str) -> None:
    """A restored branch was saved where it was pushed: its commit date is its last save."""
    if state_dir is None:
        return
    record_push(state_dir, branch, _git(folder, "log", "-1", "--format=%cI", tracking).strip())


def only_chassis_commits(meta: Path) -> bool:
    """Every commit of this project memory is chassis's own init, and nothing is left over.

    The memory store writes its commits as ``memory: …``; ``chassis init`` writes ``chassis: …``.
    """
    if not (meta / ".git").exists():
        return False
    subjects = (run_git(meta, "log", "--format=%s") or "").splitlines()
    dirty = run_git(meta, "status", "--porcelain")
    return (
        bool(subjects)
        and all(subject.startswith("chassis: ") for subject in subjects)
        and dirty is not None
        and not dirty.strip()
    )


def user_has_content(user: UserMemory) -> bool:
    """More than chassis's own user files: the templates plus the onboarding's identity lines.

    Decided by what the files hold, not by how many commits: a memory that only carries the
    person's name, language and theme is still chassis's own first-run state.
    """
    folder = user.directory
    if not (folder / ".git").exists():
        return False
    dirty = run_git(folder, "status", "--porcelain")
    if dirty is None or dirty.strip():
        return True
    for name in USER_FILES:
        try:
            text = (folder / name).read_text(encoding="utf-8")
        except OSError:
            return True
        _, body, _ = split_frontmatter(text)
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if any(stripped.startswith(f"- {label}: ") for label in IDENTITY_LABELS.values()):
                continue
            return True
    return False


def restore_branch(source: str, branch: str, folder: Path, state_dir: Path | None = None) -> None:
    """Make *folder* (missing or empty) a git repo holding *branch* of *source*.

    ``BackupError`` when the folder is in use or the branch cannot be fetched; the folder is left
    as it was found.
    """
    if not _empty(folder):
        raise BackupError(f"{folder.name} already has content: nothing was changed")
    target = str(Path(source).expanduser()) if _is_file(source) else source.strip()
    check_url(target)
    existed = folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        _git(folder, "init", "-q", "-b", "main")
        tracking = _fetch_branch(folder, target, branch)
        _git(folder, "checkout", "-q", "-b", "main", "--no-track", tracking)
        _set_backup_remote(folder, source, target)
        _saved_at(state_dir, folder, branch, tracking)
    except BackupError:
        safefs.rmtree(folder / ".git", ignore_errors=True)
        if not existed:
            safefs.rmtree(folder, ignore_errors=True)
        raise


def import_branch(
    source: str,
    branch: str,
    meta: Path,
    keep_current: bool,
    state_dir: Path | None = None,
    check_id: Callable[[str], None] | None = None,
) -> str:
    """Replace the memory in *meta* (a git repo) with *branch* of *source*.

    The project memory's lock is held for the whole import. With *keep_current*, everything in
    the working tree (tracked, untracked, never ignored) is committed onto
    ``before-import-<YYYYMMDD-HHMM>`` first, so a confirmed import keeps uncommitted changes.
    *check_id* is called with the imported id before anything in the working tree changes, so a
    refused id leaves the memory as it was. Returns the project id of the memory.
    """
    if not (meta / ".git").exists():
        raise BackupError("this project's memory is not a git repository")
    target = str(Path(source).expanduser()) if _is_file(source) else source.strip()
    check_url(target)
    lock_path = discovery.state_dir_for(None, meta) / history.LOCK_FILE
    with history.exclusive(lock_path):
        tracking = _fetch_branch(meta, target, branch)
        ident = _imported_id(meta, tracking)
        if check_id is not None:
            check_id(ident)
        if keep_current:
            _git(meta, "add", "-A")
            try:
                git_commit(meta, f"memory: before importing {branch}")
            except GitFailed as exc:
                raise BackupError(scrub(str(exc))) from None
            _git(meta, "branch", "-f", f"before-import-{datetime.now():%Y%m%d-%H%M}", "HEAD")
        else:
            # Never -x: an ignored history/ belongs to the person, not to the import.
            _git(meta, "clean", "-q", "-fd")
        _git(meta, "reset", "-q", "--hard", tracking)
        _set_backup_remote(meta, source, target)
        _saved_at(state_dir, meta, branch, tracking)
    return ident


def restore_user(
    user: UserMemory, source: str, keep_current: bool = False, state_dir: Path | None = None
) -> None:
    """Make the ``user`` branch of *source* the user memory.

    A memory with only chassis's own files is replaced at once; one with content only when
    *keep_current* is given (it stays as ``before-import-<YYYYMMDD-HHMM>``). A memory already on
    the branch's HEAD is a success with nothing to do. ``MemoryHasContent`` when it needs the yes.
    """
    folder = user.directory
    target = str(Path(source).expanduser()) if _is_file(source) else source.strip()
    check_url(target)
    if not (folder / ".git").exists():
        if _empty(folder):
            restore_branch(source, USER_BRANCH, folder, state_dir)
            return
        raise BackupError("the user memory already has content of its own: not overwritten")
    with history.exclusive(user.store.lock_path):
        tracking = _fetch_branch(folder, target, USER_BRANCH)
        head = run_git(folder, "rev-parse", "HEAD")
        if head is not None and head == run_git(folder, "rev-parse", tracking):
            _set_backup_remote(folder, source, target)
            _saved_at(state_dir, folder, USER_BRANCH, tracking)
            return
        content = user_has_content(user)
        if content and not keep_current:
            raise MemoryHasContent("the user memory has content of its own: confirm to replace it")
        if content:
            _git(folder, "add", "-A")
            try:
                git_commit(folder, f"memory[user]: before importing {USER_BRANCH}")
            except GitFailed as exc:
                raise BackupError(scrub(str(exc))) from None
            _git(folder, "branch", "-f", f"before-import-{datetime.now():%Y%m%d-%H%M}", "HEAD")
        else:
            _git(folder, "clean", "-q", "-fd")
        _git(folder, "reset", "-q", "--hard", tracking)
        _set_backup_remote(folder, source, target)
        _saved_at(state_dir, folder, USER_BRANCH, tracking)


def use_as_backup(url: str, config_file: Path) -> None:
    """After a restore from an address: it is the backup repository from now on."""
    tomlfile.update(config_file.parent, config_file, {"memory": {"backup": url.strip()}})


def registered_ids(entries: Iterable[Any]) -> set[str]:
    """The ids of the projects already registered on this machine."""
    return {i for i in (discovery.project_id(entry.path) for entry in entries) if i}


def restore(
    source: str,
    branches: list[str],
    user: UserMemory,
    config_file: Path,
    state_dir: Path,
    registered: Iterable[str] = (),
    confirm: bool = False,
) -> dict[str, Any]:
    """Restore the chosen *branches* of *source*.

    The user memory comes back at once (only into one with chassis's own files); when it has
    content of its own, *confirm* keeps it as a ``before-import`` branch first. Each project is
    kept as "restorable", so the import menu lists it first, and comes back into its ``.chassis/``
    only when chosen there. An address (not a file) becomes the backup repository. A project whose
    id is in *registered* is already here: it is reported under ``already`` and its memory is left
    as it is (never queued).
    """
    found = {row["branch"]: row for row in list_backups(source)}
    missing = [b for b in branches if b not in found]
    if missing:
        raise BackupError(f"not in the backup: {', '.join(missing)}")
    restored_user = USER_BRANCH in branches
    if restored_user:
        restore_user(user, source, keep_current=confirm, state_dir=state_dir)
    here = set(registered)
    chosen = [found[b] for b in branches if b != USER_BRANCH]
    already = [row["id"] for row in chosen if row["id"] in here]
    projects = [row for row in chosen if row["id"] not in here]
    for row in projects:
        add_restorable(state_dir, row["id"], row["name"], source)
    if not _is_file(source):
        use_as_backup(source, config_file)
        if user.exists():
            sync.set_remote(user.directory, source.strip(), BACKUP_REMOTE)
    return {
        "user": restored_user,
        "projects": [row["id"] for row in projects],
        "already": already,
    }


def download_name(user_name: str, now: datetime | None = None) -> str:
    """``<user>_chassis_mem_<YYYYMMDD-HHMM>.bundle`` (local time) for the exported file; the user
    name is reduced to safe file characters."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", user_name).strip("._-") or "user"
    stamp = (now or datetime.now().astimezone()).strftime("%Y%m%d-%H%M")
    return f"{safe}_chassis_mem_{stamp}.bundle"
