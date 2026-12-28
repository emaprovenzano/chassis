"""Framework-neutral git helper."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .procs import resolve_executable

GIT_TIMEOUT = 10
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "dist",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".chassis",
    }
)


#: Keys of a repo's own config that name a program git runs while it reads or commits files; an
#: empty filter means "no filter". The programs of a diff are switched off by option.
FILTER_KEYS = re.compile(r"^filter\..*\.(?:clean|smudge|process)$", re.IGNORECASE)
SIGN_KEYS = re.compile(r"^(?:commit|tag)\.gpgsign$", re.IGNORECASE)
#: The ones it runs to reach a remote or to merge: they cannot be switched off one by one.
REMOTE_KEYS = re.compile(
    r"^(?:core\.(?:sshcommand|gitproxy|askpass|alternaterefscommand)|credential\..*"
    r"|remote\..*\.(?:uploadpack|receivepack|vcs)|protocol\..*|merge\..*\.driver)$",
    re.IGNORECASE,
)
REMOTE_COMMANDS = frozenset({"clone", "fetch", "ls-remote", "merge", "pull", "push", "rebase"})
#: What each command is told so that it runs no program and never enters a submodule, which has a
#: config of its own.
SAFE_OPTIONS = {
    "diff": ("--no-ext-diff", "--no-textconv", "--ignore-submodules=dirty"),
    "log": ("--no-ext-diff", "--no-textconv"),
    "show": ("--no-ext-diff", "--no-textconv"),
    "status": ("--ignore-submodules=dirty",),
    "fetch": ("--no-recurse-submodules",),
    "push": ("--no-recurse-submodules",),
}
REMOTE_REFUSED = (
    "refused: the git config of this folder names a program or a protocol ({key}). "
    "Remove it there, or move it to your own git config"
)
GIT_TOO_OLD = "refused: chassis needs git 2.26 or later"


def _own_keys(
    git: str, directory: Path, git_dir: Path | None, timeout: float, env: dict[str, str] | None
) -> list[str] | None:
    """The keys of the repo's own config (the user's global one is trusted); ``None`` when git
    is too old to tell them apart.

    A clone does not bring a config, an unpacked archive or a shared folder does. Listing the
    names runs nothing.
    """
    command = [git, "-C", str(directory), "-c", "safe.bareRepository=explicit"]
    if git_dir is not None:
        command.append(f"--git-dir={git_dir}")
    listed = subprocess.run(
        [*command, "config", "--includes", "--show-scope", "--name-only", "-z", "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env=env,
    )
    if listed.returncode == 129:  # an unknown option
        return None
    fields = listed.stdout.split("\0")
    pairs = zip(fields[::2], fields[1::2], strict=False)
    return [key for scope, key in pairs if scope in ("local", "worktree")]


def _subcommand(args: tuple[str, ...]) -> int:
    """The index of the subcommand in *args*, after any ``-c key=value``."""
    index = 0
    while index < len(args) and args[index] == "-c":
        index += 2
    return index


def git_run(
    directory: Path,
    *args: str,
    timeout: float = GIT_TIMEOUT,
    env: dict[str, str] | None = None,
    git_dir: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """``git -C directory args``, the one place git is spawned; raises what subprocess raises.

    Every call disables hooks, implicit bare repositories and the programs the repo's own config
    names, so repo content never chooses a command git runs. With *git_dir*
    git uses that folder as its git directory instead of discovering one; ``-C`` still sets the
    working directory.
    """
    command = [
        resolve_executable("git"),
        "-C",
        str(directory),
        "-c",
        "core.fsmonitor=false",
        "-c",
        "safe.bareRepository=explicit",
        "-c",
        f"core.hooksPath={os.devnull}",
    ]
    at = _subcommand(args)
    subcommand = args[at] if at < len(args) else ""
    keys = _own_keys(command[0], directory, git_dir, timeout, env)
    if keys is None:
        return subprocess.CompletedProcess(command, 128, "", GIT_TOO_OLD)
    for key in keys:
        if FILTER_KEYS.fullmatch(key):
            driver = key.rsplit(".", 1)[0]
            command += ["-c", f"{key}=", "-c", f"{driver}.required=false"]
        elif SIGN_KEYS.fullmatch(key):
            command += ["-c", f"{key}=false"]
        elif subcommand in REMOTE_COMMANDS and REMOTE_KEYS.fullmatch(key):
            return subprocess.CompletedProcess(command, 128, "", REMOTE_REFUSED.format(key=key))
    if git_dir is not None:
        command.append(f"--git-dir={git_dir}")
    return subprocess.run(
        [*command, *args[: at + 1], *SAFE_OPTIONS.get(subcommand, ()), *args[at + 1 :]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env=env,
    )


def run_git(directory: Path, *args: str) -> str | None:
    """Run ``git -C directory args``; return stdout or ``None`` on failure."""
    try:
        result = git_run(directory, *args)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def repo_dirs(root: Path, excluded: frozenset[str] = EXCLUDED_DIRS) -> list[tuple[str, Path]]:
    """``(path relative to root, directory)`` of the git repos of a project.

    The root itself comes first as ``"."`` when it is a repo; then its git child repos.
    """
    found: list[tuple[str, Path]] = []
    if (root / ".git").exists():
        found.append((".", root))
    try:
        children = sorted(root.iterdir())
    except OSError:
        return found
    for child in children:
        try:
            if (
                child.name in excluded
                or child.is_symlink()
                or not child.is_dir()
                or not (child / ".git").exists()
            ):
                continue
        except OSError:
            continue
        found.append((child.name, child))
    return found


class GitFailed(RuntimeError):
    """A git command that had to succeed did not."""


def git_checked(directory: Path, *args: str) -> None:
    result = git_run(directory, *args, timeout=30)
    if result.returncode != 0:
        raise GitFailed(f"git {args[0]} failed: {(result.stderr or '').strip()[:200]}")


def git_init(directory: Path) -> None:
    """``git init`` on ``main``, whatever the user's git is set to."""
    try:
        git_checked(directory, "init", "-q", "-b", "main")
    except GitFailed:  # git before 2.28 has no -b
        git_checked(directory, "init", "-q")


def default_branch(directory: Path) -> str:
    """The branch the others are compared with: the remote's default, ``main``, ``master``,
    else the current one.

    The remote's default is given as ``origin/<name>`` when it has no local branch.
    """
    listing = run_git(
        directory, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads", "refs/remotes"
    )
    known = (listing or "").split()
    remote = (
        run_git(directory, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or ""
    ).strip()
    if remote in known:
        local = remote.removeprefix("origin/")
        return local if local in known else remote
    for name in ("main", "master"):
        if name in known:
            return name
    # `symbolic-ref` also names the branch of a repo with no commit; it fails on a detached HEAD.
    return (run_git(directory, "symbolic-ref", "--short", "HEAD") or "HEAD").strip()


def identity_args(directory: Path) -> list[str]:
    """``-c user.*`` options giving a chassis identity when the user has none."""
    identity: list[str] = []
    for key, fallback in (("user.name", "chassis"), ("user.email", "chassis@localhost")):
        if not (run_git(directory, "config", key) or "").strip():
            identity += ["-c", f"{key}={fallback}"]
    return identity


def git_commit(directory: Path, message: str, paths: tuple[str, ...] = ()) -> None:
    """Commit what is staged (nothing staged is fine); a chassis identity if the user has none.

    With *paths* the commit is limited to them, whatever else is staged.
    """
    if (
        run_git(directory, "diff", "--cached", "--quiet", *(("--", *paths) if paths else ()))
        is not None
    ):
        return  # exit 0: nothing staged
    tail = ("--", *paths) if paths else ()
    git_checked(
        directory,
        *identity_args(directory),
        "-c", "commit.gpgsign=false", "commit", "-q", "-m", message, *tail,
    )  # fmt: skip
