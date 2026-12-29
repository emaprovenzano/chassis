"""Project conventions in the meta ``chassis.toml``: ``[git]`` and ``[[checks]]``.

A missing key means no rule: nothing is invented. The same keys are the defaults offered for new
projects under ``[defaults.git]`` of the user's ``config.toml``.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, cast

from . import logs
from .gitutil import git_checked, git_commit, run_git
from .tomlfile import quote, read_repo, replace_tables, write_checked

METADATA_FILE = "chassis.toml"
COMMIT_STYLES = ("conventional", "free")
MERGES = ("no-ff", "ff", "squash")
PUSHES = ("never", "on-request")
PLACEHOLDERS = ("{type}", "{ticket}", "{slug}")
GIT_KEYS = ("branch_pattern", "commit_style", "merge", "push")
BRANCH_CHOICES = ("feat/{slug}", "{type}/{ticket}-{slug}", "main")
GIT_HEADER = re.compile(r"^\s*\[\s*git\s*\]")
CHECKS_HEADER = re.compile(r"^\s*\[\[\s*checks\s*\]\]")
TEMPLATE_RE = re.compile(r"^(?:[A-Za-z0-9._/-]|\{type\}|\{ticket\}|\{slug\})+$")


DEFAULT_LOOP_LIMIT = 20
LOOP_LIMIT_MAX = 1000


class InvalidConf(ValueError):
    """A convention value that is not allowed."""


@dataclass(frozen=True)
class Check:
    repo: str
    cmd: str


def checks_hash(checks: list[Check]) -> str | None:
    """The fingerprint of the checks a person accepted; ``None`` when there are none.

    File order counts: the same checks in another order are a change the person must accept
    """
    if not checks:
        return None
    payload = json.dumps([[c.repo, c.cmd] for c in checks], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class ProjectConf:
    git: dict[str, str] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)


def validate_git(git: dict[str, Any]) -> dict[str, str]:
    clean: dict[str, str] = {}
    for key, value in git.items():
        if key not in GIT_KEYS:
            raise InvalidConf(f"unknown git setting: {key}")
        if value in (None, ""):
            continue
        if not isinstance(value, str):
            raise InvalidConf(f"{key} must be text")
        if key == "branch_pattern" and not (value == "main" or TEMPLATE_RE.fullmatch(value)):
            raise InvalidConf(f"bad branch pattern: {value!r} (use {', '.join(PLACEHOLDERS)})")
        allowed = {"commit_style": COMMIT_STYLES, "merge": MERGES, "push": PUSHES}.get(key)
        if allowed and value not in allowed:
            raise InvalidConf(f"{key} must be one of {', '.join(allowed)}")
        clean[key] = value
    return clean


def _one_line(value: str) -> bool:
    """A single line with no control character other than a tab, and no invisible one: what the
    person accepts is what runs."""
    return value.splitlines() == [value] and all(
        char == "\t" or unicodedata.category(char) not in ("Cc", "Cf") for char in value
    )


def validate_checks(checks: list[Check]) -> list[Check]:
    for check in checks:
        repo = Path(check.repo)
        rooted = PureWindowsPath(check.repo).anchor or PurePosixPath(check.repo).anchor
        if rooted or repo.is_absolute() or ".." in repo.parts or not check.repo.strip():
            raise InvalidConf(f"bad repo path: {check.repo!r}")
        if not _one_line(check.repo):
            raise InvalidConf(f"bad repo path: {check.repo!r}")
        if not check.cmd.strip() or not _one_line(check.cmd):
            raise InvalidConf("a check needs a one-line command")
    return checks


def read(meta_dir: Path) -> ProjectConf:
    data = read_repo(Path(meta_dir), Path(meta_dir) / METADATA_FILE)
    return from_data(data) if data is not None else ProjectConf()


def from_data(data: dict[str, Any]) -> ProjectConf:
    raw = data.get("git")
    git: dict[str, str] = {}
    for key, value in raw.items() if isinstance(raw, dict) else []:
        try:
            git.update(validate_git({key: value}))
        except InvalidConf:
            # These values reach the prompt: a clone does not choose their text.
            logs.event("conf", "git.invalid", key=str(key)[:80])
    raw_checks = data.get("checks")
    checks: list[Check] = []
    for row in raw_checks if isinstance(raw_checks, list) else []:
        if not (
            isinstance(row, dict)
            and isinstance(row.get("repo"), str)
            and isinstance(row.get("cmd"), str)
        ):
            continue
        check = Check(row["repo"], row["cmd"])
        try:
            validate_checks([check])
        except InvalidConf:
            # A clone may carry a check chassis would refuse: it never runs.
            logs.event("conf", "check.invalid", repo=check.repo[:80])
            continue
        checks.append(check)
    return ProjectConf(git, checks)


def is_loop_limit(value: Any) -> bool:
    """A usable limit: an int (not a bool) from 1 to :data:`LOOP_LIMIT_MAX`."""
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= LOOP_LIMIT_MAX


def validate_loop_limit(value: Any) -> int:
    """A positive int up to :data:`LOOP_LIMIT_MAX`; anything else is a bad setting."""
    if not is_loop_limit(value):
        raise InvalidConf(f"loop_limit must be an integer between 1 and {LOOP_LIMIT_MAX}")
    return cast(int, value)


def write(
    base: Path,
    meta_dir: Path,
    git: dict[str, Any] | None = None,
    checks: list[Check] | None = None,
) -> None:
    """Replace ``[git]`` and/or the ``[[checks]]``; keep every other key.

    *base* is the project root: the file must stay inside it.
    """
    path = Path(meta_dir) / METADATA_FILE
    clean_git = validate_git(git) if git is not None else None
    clean_checks = validate_checks(checks) if checks is not None else None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    headers: list[re.Pattern[str]] = []
    blocks: list[str] = []
    if clean_git is not None:
        headers.append(GIT_HEADER)
        if clean_git:
            lines = "\n".join(f"{k} = {quote(v)}" for k, v in clean_git.items())
            blocks.append(f"[git]\n{lines}")
    if clean_checks is not None:
        headers.append(CHECKS_HEADER)
        blocks += [
            f"[[checks]]\nrepo = {quote(c.repo)}\ncmd = {quote(c.cmd)}" for c in clean_checks
        ]
    if headers:
        write_checked(base, path, replace_tables(text, headers, blocks))


def commit_conf(meta: Path, subject: str) -> bool:
    """Commit ``chassis.toml`` in the meta repo when it has uncommitted changes.

    The commit is limited to that file: other staged files stay staged. Returns whether it made a
    commit.
    """
    if not (meta / ".git").exists():
        return False
    status = run_git(meta, "status", "--porcelain", "--", METADATA_FILE)
    if not status or not status.strip():
        return False
    git_checked(meta, "add", "--", METADATA_FILE)
    before = (run_git(meta, "rev-parse", "HEAD") or "").strip()
    git_commit(meta, subject, (METADATA_FILE,))
    after = (run_git(meta, "rev-parse", "HEAD") or "").strip()
    return bool(after) and after != before


TEXT = {
    "en": {
        "branch_main": "Branches: commit directly on `main`.",
        "branch": (
            "Branches: `{value}` ({type} feat/fix/chore/docs, {ticket} task id, "
            "{slug} short kebab-case name)."
        ),
        "conventional": "Commits: Conventional Commits.",
        "free": "Commits: free-form messages.",
        "no-ff": "Merge: merge with `--no-ff`.",
        "ff": "Merge: fast-forward only.",
        "squash": "Merge: squash.",
        "never": "Push: never.",
        "on-request": "Push: only when the user asks.",
        "done": "Done = {value}.",
    },
    "it": {
        "branch_main": "Rami: commit direttamente su `main`.",
        "branch": (
            "Rami: `{value}` ({type} feat/fix/chore/docs, {ticket} id del compito, "
            "{slug} nome breve in kebab-case)."
        ),
        "conventional": "Commit: Conventional Commits.",
        "free": "Commit: messaggi liberi.",
        "no-ff": "Merge: merge con `--no-ff`.",
        "ff": "Merge: solo fast-forward.",
        "squash": "Merge: squash.",
        "never": "Push: mai.",
        "on-request": "Push: solo se l'utente lo chiede.",
        "done": "Fatto = {value}.",
    },
}


def _code(text: str) -> str:
    """*text* as inline code that its own backticks cannot close."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if longest else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def render_lines(conf: ProjectConf) -> list[str]:
    """The project settings as instruction lines; nothing for a key that is not set."""
    text = TEXT["en"]
    lines: list[str] = []
    pattern = conf.git.get("branch_pattern")
    if pattern == "main":
        lines.append(text["branch_main"])
    elif pattern:
        lines.append(text["branch"].replace("{value}", pattern))
    for key in ("commit_style", "merge", "push"):
        value = conf.git.get(key)
        if value in text:
            lines.append(text[value])
    if conf.checks:
        done = "; ".join(f"{_code(c.repo)}: {_code(c.cmd)}" for c in conf.checks)
        lines.append(text["done"].replace("{value}", done))
    return lines
