"""Whether an agent's own login works: ``ok``, ``signed_out``, ``expired`` or ``unknown``.

Read-only and quick: each agent's own status command, never a token spent. Claude says when its
login expires; OpenCode and Codex only say whether credentials are stored (nothing they print
carries an expiry), so for them ``ok`` means "credentials present". The account fields some of
these commands print (email, organisation) are never read: the kind of login is the
plan, the API key or the provider names, nothing that names the person.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..core import userdirs
from ..engines.acp_common import AcpStartError
from ..engines.harnesses import Harness
from ..engines.profiles.claude import claude_executable

OK = "ok"
SIGNED_OUT = "signed_out"
EXPIRED = "expired"
UNKNOWN = "unknown"
CHECK_S = 10.0
#: What the login is, never the account itself.
ACCOUNT = "account"
API_KEY = "api_key"
PROVIDERS = "providers"
CONSOLE = "console"
LOGIN_API_ATTEMPTS = 3
LOGIN_API_RETRY_S = 2.0

#: Agents whose status command only says stored / not stored: the command and a text of its output
#: that means "no" even when it exits 0.
STORED_CHECKS: dict[str, tuple[tuple[str, ...], str]] = {
    "opencode": (("opencode", "auth", "list"), "No authenticated"),
    "codex": (("codex", "login", "status"), ""),
    "antigravity": (("agy", "usage"), "Please sign in"),
}
#: What an OpenCode command prints when the Console login expired (``OpencodeConsole.SignedOut``).
CONSOLE_SIGNED_OUT = ("signedout", "signed out", "not authenticated", "unauthorized", "401")


@dataclass(frozen=True)
class Login:
    state: str = UNKNOWN
    #: ISO date-time the login stops working, when the agent says.
    expires_at: str | None = None
    #: ``account`` (a plan login), ``api_key``, ``providers`` (OpenCode's Console account) or
    #: empty when the agent does not say.
    kind: str = ""
    #: The plan ("claude.ai · Pro", "ChatGPT") or the provider names ("OpenCode Go · …").
    detail: str | None = None


def _run(argv: tuple[str, ...]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(  # noqa: S603 - fixed argv, no shell
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CHECK_S,
            stdin=subprocess.DEVNULL,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _text(done: subprocess.CompletedProcess[str]) -> str:
    return f"{done.stdout}\n{done.stderr}".lower()


def _claude(now: datetime) -> Login:
    try:
        argv = (claude_executable(), "auth", "status")
    except AcpStartError:
        return Login()
    done = _run(argv)
    # Claude exits 1 when signed out but still prints the JSON that says so: the answer decides,
    # not the exit code.
    if done is None:
        return Login()
    try:
        status: Any = json.loads(done.stdout)
        logged_in = status["loggedIn"]
        raw_expiry = status.get("loginExpiresAt")
    except (ValueError, KeyError, TypeError, AttributeError):
        return Login()
    if logged_in is not True:
        return Login(SIGNED_OUT)
    kind, detail = _claude_kind(status)
    if not isinstance(raw_expiry, str):
        return Login(OK, None, kind, detail)  # signed in with no expiry (an API key)
    try:
        expiry = datetime.fromisoformat(raw_expiry.replace("Z", "+00:00"))
    except ValueError:
        return Login(OK, None, kind, detail)
    return Login(EXPIRED if expiry <= now else OK, raw_expiry, kind, detail)


def _claude_kind(status: dict[str, Any]) -> tuple[str, str | None]:
    """``authMethod``/``subscriptionType``: "Account claude.ai · Pro" or "API key"."""
    method = status.get("authMethod")
    if method != "claude.ai":
        return (API_KEY, None) if isinstance(method, str) else ("", None)
    plan = status.get("subscriptionType") or status.get("planTier")
    if isinstance(plan, str) and plan.strip():
        return (ACCOUNT, f"claude.ai · {plan.strip().capitalize()}")
    return (ACCOUNT, "claude.ai")


def _stored(argv: tuple[str, ...], signed_out: str) -> Login:
    done = _run(argv)
    if done is None:
        return Login()
    if done.returncode != 0 or (signed_out and signed_out in done.stdout + done.stderr):
        return Login(SIGNED_OUT)
    return Login(OK)


def _codex() -> Login:
    """``codex login status``: the ChatGPT account or an API key."""
    done = _run(("codex", "login", "status"))
    if done is None:
        return Login()
    text = _text(done)
    if done.returncode != 0 or "not logged in" in text:
        return Login(SIGNED_OUT)
    if "chatgpt" in text:
        return Login(OK, None, ACCOUNT, "ChatGPT")
    if "api key" in text:
        return Login(OK, None, API_KEY)
    return Login(OK)


def _opencode() -> Login:
    """Stored credentials are not enough: the Console login can have expired."""
    stored = _stored(*STORED_CHECKS["opencode"])
    if stored.state != OK:
        return stored
    names, signed_out = _opencode_providers()
    if signed_out:
        return Login(SIGNED_OUT, None, CONSOLE)
    if names:
        return Login(OK, None, PROVIDERS, " · ".join(names))
    return Login(OK)


def _opencode_providers() -> tuple[list[str], bool]:
    """The Console providers by name, and whether the Console login is gone."""
    for attempt in range(LOGIN_API_ATTEMPTS):
        done = _run(("opencode", "api", "GET", "/api/provider"))
        if done is not None:
            compact = "".join(_text(done).split())
            if any(marker.replace(" ", "") in compact for marker in CONSOLE_SIGNED_OUT):
                return [], True
            try:
                payload: Any = json.loads(done.stdout)
            except ValueError:
                names: list[str] = []
            else:
                data = payload.get("data") if isinstance(payload, dict) else None
                names = (
                    [
                        str(item["name"])
                        for item in data
                        if isinstance(item, dict)
                        and isinstance(item.get("name"), str)
                        and item["name"]
                    ]
                    if isinstance(data, list)
                    else []
                )
            if names:
                return names, False
        if attempt + 1 < LOGIN_API_ATTEMPTS:
            time.sleep(LOGIN_API_RETRY_S)
    return [], False


def login_of(harness: Harness, now: datetime | None = None) -> Login:
    """The login state of *harness*; ``unknown`` when it cannot be told (not installed, no
    status command, no answer)."""
    if harness.missing():
        return Login()
    if harness.id == "claude-code":
        return _claude(now or datetime.now(UTC))
    if harness.id == "codex":
        return _codex()
    if harness.id == "opencode":
        return _opencode()
    check = STORED_CHECKS.get(harness.id)
    return _stored(*check) if check else Login()


def login_row(harness: Harness, login: Login) -> tuple[str, str, str]:
    """One ``chassis doctor`` line: (status, area, text)."""
    run = f"run `{harness.login_hint}`" if harness.login_hint else "sign in from its own settings"
    day = login.expires_at[:10] if login.expires_at else None
    if login.state == OK:
        until = f"signed in, valid until {day}" if day else "credentials present (no expiry known)"
        return ("ok", "login", f"{harness.label}: {until}")
    if login.state == EXPIRED:
        return ("warn", "login", f"{harness.label}: login expired on {day}; {run}")
    if login.state == SIGNED_OUT:
        return ("warn", "login", f"{harness.label}: not signed in; {run}")
    return ("warn", "login", f"{harness.label}: login state unknown")
