"""Login for the one-server-per-user setup: one-time codes and browser sessions.

``chassis`` writes a one-time code (hash only, 60 s, single use) to the user state dir; the
server exchanges it for a session cookie. The cookie value is a random secret whose hash is
stored in the user state dir, so a session survives a server restart and no token is ever
printed, logged, put in a URL, nor in a process's arguments.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .filelock import file_lock

CODE_TTL_S = 60
#: The code in a browser path lives in the URL: 20 s, the shortest that lets the browser open.
BROWSER_CODE_TTL_S = 20
SESSION_TTL_S = 7 * 24 * 3600
#: A CLI session lasts one command: it only has to cover the request it was made for.
CLI_SESSION_TTL_S = 600
#: How often a session's ``last_seen`` is written: no write per request.
TOUCH_EVERY_S = 300
CODES_DIR = "login-codes"
SESSIONS_FILE = "sessions.json"
TOKEN_FILE = "token.sha256"
SESSIONS_VERSION = 2


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp, path)


class CodeStore:
    """One-time login codes: ``<state>/login-codes/<sha256(code)>`` holding the expiry."""

    def __init__(self, state_dir: Path) -> None:
        self.dir = Path(state_dir) / CODES_DIR

    def issue(self, ttl_s: int = CODE_TTL_S, now: float | None = None) -> str:
        code = secrets.token_urlsafe(24)
        expires = (time.time() if now is None else now) + ttl_s
        self._prune(now)
        write_private(self.dir / digest(code), f"{expires}\n")
        return code

    def redeem(self, code: str, now: float | None = None) -> bool:
        """True once per code, and only before it expires."""
        path = self.dir / digest(code)
        try:
            expires = float(path.read_text(encoding="utf-8"))
            path.unlink()  # whoever unlinks it first wins: single use
        except (OSError, ValueError):
            return False
        return (time.time() if now is None else now) <= expires

    def clear(self) -> None:
        """Forget every code not used yet."""
        for path in list(self.dir.glob("*")):
            path.unlink(missing_ok=True)

    def _prune(self, now: float | None) -> None:
        current = time.time() if now is None else now
        try:
            files = list(self.dir.iterdir())
        except OSError:
            return
        for path in files:
            try:
                if float(path.read_text(encoding="utf-8")) < current:
                    path.unlink()
            except (OSError, ValueError):
                continue


class SessionStore:
    """Signed-in browsers and windows: hashes of the cookie secrets, in ``<state>/sessions.json``.

    ``sessions.json`` v2: ``{"version": 2, "sessions": {<sha256(secret)>: {"created": float,
    "last_seen": float, "kind": "app" | "browser" | "cli", "label": str}}}``. A v1 file
    (``{hash: created}``) is read as browser sessions with no label; the next save writes v2.
    """

    def __init__(self, state_dir: Path) -> None:
        self.path = Path(state_dir) / SESSIONS_FILE
        self._lock = self.path.with_name(SESSIONS_FILE + ".lock")

    @staticmethod
    def _ttl(kind: str) -> int:
        return CLI_SESSION_TTL_S if kind == "cli" else SESSION_TTL_S

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        raw = data.get("sessions") if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            return {}
        sessions: dict[str, dict[str, Any]] = {}
        for key, value in raw.items():
            if isinstance(value, (int, float)):  # v1: the creation time only
                sessions[key] = {
                    "created": float(value),
                    "last_seen": float(value),
                    "kind": "browser",
                    "label": "",
                }
                continue
            if not isinstance(value, dict):
                continue
            created = value.get("created")
            last_seen = value.get("last_seen", created)
            if not isinstance(created, (int, float)) or not isinstance(last_seen, (int, float)):
                continue
            kind = value.get("kind")
            sessions[key] = {
                "created": float(created),
                "last_seen": float(last_seen),
                "kind": kind if kind in ("app", "browser", "cli") else "browser",
                "label": value.get("label") if isinstance(value.get("label"), str) else "",
            }
        return sessions

    def _save(self, sessions: dict[str, dict[str, Any]]) -> None:
        write_private(
            self.path, json.dumps({"version": SESSIONS_VERSION, "sessions": sessions}) + "\n"
        )

    def _live(self, sessions: dict[str, dict[str, Any]], now: float) -> dict[str, dict[str, Any]]:
        return {
            key: value
            for key, value in sessions.items()
            if float(value["created"]) + self._ttl(str(value["kind"])) > now
        }

    def create(self, kind: str = "browser", label: str = "", now: float | None = None) -> str:
        current = time.time() if now is None else now
        secret = secrets.token_urlsafe(32)
        with file_lock(self._lock):
            sessions = self._live(self._load(), current)
            sessions[digest(secret)] = {
                "created": current,
                "last_seen": current,
                "kind": kind,
                "label": label,
            }
            self._save(sessions)
        return secret

    def valid(self, secret: str | None, now: float | None = None) -> bool:
        if not secret:
            return False
        entry = self._load().get(digest(secret))
        if entry is None:
            return False
        return float(entry["created"]) + self._ttl(str(entry["kind"])) > (
            time.time() if now is None else now
        )

    def touch(self, secret: str | None, now: float | None = None) -> None:
        """Record a use; written at most once per ``TOUCH_EVERY_S`` (no write per request)."""
        if not secret:
            return
        current = time.time() if now is None else now
        with file_lock(self._lock):
            sessions = self._live(self._load(), current)
            entry = sessions.get(digest(secret))
            if entry is None or current - float(entry["last_seen"]) <= TOUCH_EVERY_S:
                return
            entry["last_seen"] = current
            self._save(sessions)

    def list(self, now: float | None = None) -> list[SessionInfo]:
        """The live sessions the person can see, most recently used first; CLI ones stay hidden."""
        current = time.time() if now is None else now
        rows = [
            SessionInfo(
                id=key[:16],
                kind=str(value["kind"]),
                label=str(value["label"]),
                created=float(value["created"]),
                last_seen=float(value["last_seen"]),
            )
            for key, value in self._live(self._load(), current).items()
            if value["kind"] != "cli"
        ]
        return sorted(rows, key=lambda row: row.last_seen, reverse=True)

    def id_of(self, secret: str | None) -> str | None:
        if not secret:
            return None
        hashed = digest(secret)
        return hashed[:16] if hashed in self._load() else None

    def revoke_id(self, session_id: str, now: float | None = None) -> bool:
        """End one live browser or app session by its 16-char id; a prefix or a CLI one never."""
        if len(session_id) != 16:
            return False
        current = time.time() if now is None else now
        with file_lock(self._lock):
            sessions = self._live(self._load(), current)
            match = next(
                (
                    key
                    for key, value in sessions.items()
                    if key[:16] == session_id and value["kind"] != "cli"
                ),
                None,
            )
            if match is None:
                return False
            del sessions[match]
            self._save(sessions)
            return True

    def revoke_others(self, secret: str | None, now: float | None = None) -> int:
        """End every live session but this one and the CLI ones; the number ended."""
        if not secret:
            return 0
        current = time.time() if now is None else now
        with file_lock(self._lock):
            sessions = self._live(self._load(), current)
            keep = digest(secret)
            kept = {
                key: value
                for key, value in sessions.items()
                if value["kind"] == "cli" or key == keep
            }
            ended = len(sessions) - len(kept)
            if ended:
                self._save(kept)
            return ended

    def revoke(self, secret: str | None, now: float | None = None) -> bool:
        """End one browser session; ``False`` when it was not live any more."""
        if not secret:
            return False
        current = time.time() if now is None else now
        with file_lock(self._lock):
            live = self._live(self._load(), current)
            hashed = digest(secret)
            if hashed not in live:
                return False
            del live[hashed]
            self._save(live)
            return True

    def revoke_all(self) -> None:
        with file_lock(self._lock):
            self._save({})


@dataclass(frozen=True)
class SessionInfo:
    """One signed-in browser or window, as the UI lists it; the secret never leaves the server."""

    id: str
    kind: str
    label: str
    created: float
    last_seen: float


@contextlib.contextmanager
def cli_session(state_dir: Path) -> Iterator[str]:
    """A throw-away session for one CLI request: created here, revoked on the way out."""
    store = SessionStore(state_dir)
    secret = store.create(kind="cli")
    try:
        yield secret
    finally:
        store.revoke(secret)


def device_of(user_agent: str) -> tuple[str, str]:
    """What a User-Agent says the client is: ``(kind, label)``, never a version number.

    The app window's QtWebEngine is ``app``; every other client is a browser, named by its
    family and its OS when the header carries one (``"Firefox · Linux"``).
    """
    if "QtWebEngine" in user_agent:
        return "app", "chassis app"
    browser = next(
        (
            label
            for token, label in (
                ("Edg/", "Edge"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if token in user_agent
        ),
        "Browser",
    )
    system = next(
        (
            label
            for token, label in (
                ("Windows", "Windows"),
                ("Android", "Android"),
                ("iPhone", "iOS"),
                ("iPad", "iOS"),
                ("Mac OS X", "macOS"),
                ("Linux", "Linux"),
            )
            if token in user_agent
        ),
        None,
    )
    return "browser", f"{browser} · {system}" if system else browser


def identity_proof(key: str, port: int, nonce: str) -> str:
    """What the server on *port* answers to *nonce*: only who holds the key of ``server.json`` can.
    The port is in it, so another program cannot pass on the answer of a server elsewhere."""
    return hmac.new(key.encode(), f"{port}:{nonce}".encode(), "sha256").hexdigest()


def ensure_token_hash(state_dir: Path) -> str:
    """The hash of the server's own token; created once, the token itself is discarded.

    Header token auth stays available to internal callers that know the secret (never a URL,
    never a cookie), but nothing prints it: people log in through codes.
    """
    path = Path(state_dir) / TOKEN_FILE
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        value = ""
    if value:
        return value
    value = digest(secrets.token_urlsafe(32))
    write_private(path, value + "\n")
    return value
