"""Login codes and sessions: one per device, listed and ended by their exact id."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from chassis.core.auth import (
    BROWSER_CODE_TTL_S,
    CLI_SESSION_TTL_S,
    SESSION_TTL_S,
    TOUCH_EVERY_S,
    CodeStore,
    SessionStore,
    device_of,
    digest,
)

WEEK_S = 7 * 24 * 3600


def test_a_v1_file_is_read_as_browser_sessions(tmp_path: Path) -> None:
    secret = "v1-secret"
    created = time.time() - 100
    (tmp_path / "sessions.json").write_text(
        json.dumps({"sessions": {digest(secret): created}}), encoding="utf-8"
    )
    store = SessionStore(tmp_path)

    assert store.valid(secret) is True
    assert store.id_of(secret) == digest(secret)[:16]
    rows = store.list()
    assert len(rows) == 1 and (rows[0].kind, rows[0].label) == ("browser", "")

    cli = store.create(kind="cli")  # the next save writes v2
    data = json.loads((tmp_path / "sessions.json").read_text(encoding="utf-8"))
    assert data["version"] == 2
    assert isinstance(data["sessions"][digest(cli)], dict)


def test_the_ttl_depends_on_the_kind(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = 1_000_000.0
    app = store.create(kind="app", now=now)
    cli = store.create(kind="cli", now=now)

    assert store.valid(app, now=now + SESSION_TTL_S - 1) is True
    assert store.valid(app, now=now + SESSION_TTL_S + 1) is False
    assert store.valid(cli, now=now + CLI_SESSION_TTL_S - 1) is True
    assert store.valid(cli, now=now + CLI_SESSION_TTL_S + 1) is False


def test_touch_writes_at_most_once_every_five_minutes(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = 1_000_000.0
    secret = store.create(kind="browser", now=now)

    store.touch(secret, now=now + 100)
    assert store.list(now=now + 100)[0].last_seen == now  # not written

    store.touch(secret, now=now + TOUCH_EVERY_S + 1)
    assert store.list(now=now + TOUCH_EVERY_S + 1)[0].last_seen == now + TOUCH_EVERY_S + 1


def test_the_list_hides_cli_and_expired_sessions(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = 1_000_000.0
    store.create(kind="browser", label="this", now=now)
    store.create(kind="app", label="chassis app", now=now)
    store.create(kind="cli", now=now)
    store.create(kind="browser", label="old", now=now - SESSION_TTL_S - 1)

    rows = store.list(now=now)

    assert {row.kind for row in rows} == {"browser", "app"}
    assert {row.label for row in rows} == {"this", "chassis app"}


def test_revoke_id_needs_the_whole_id(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    secret = store.create(kind="browser", label="Firefox · Linux")
    session_id = store.id_of(secret)

    assert session_id is not None and len(session_id) == 16
    assert store.revoke_id(session_id[:1]) is False  # a prefix is not an id
    assert store.revoke_id(session_id[:15]) is False  # 15 chars are not an id
    assert store.valid(secret) is True
    assert store.revoke_id(session_id) is True
    assert store.valid(secret) is False


def test_revoke_id_never_ends_a_cli_session(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    secret = store.create(kind="cli")
    session_id = store.id_of(secret)

    assert session_id is not None
    assert store.revoke_id(session_id) is False
    assert store.valid(secret) is True


def test_revoke_others_counts_only_the_live_ones(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = time.time()
    current = store.create(kind="browser", label="this", now=now)
    other = store.create(kind="browser", label="other", now=now)
    expired = store.create(kind="browser", label="old", now=now - WEEK_S - 3600)
    assert store.valid(expired, now=now) is False

    assert store.revoke_others(current, now=now) == 1  # the expired one is not counted

    assert store.valid(current, now=now) is True
    assert store.valid(other, now=now) is False


def test_a_browser_code_is_refused_after_twenty_seconds(tmp_path: Path) -> None:
    codes = CodeStore(tmp_path)
    now = 1_000_000.0
    early = codes.issue(ttl_s=BROWSER_CODE_TTL_S, now=now)
    late = codes.issue(ttl_s=BROWSER_CODE_TTL_S, now=now)

    assert codes.redeem(early, now=now + BROWSER_CODE_TTL_S - 1) is True
    assert codes.redeem(late, now=now + BROWSER_CODE_TTL_S + 1) is False


@pytest.mark.parametrize(
    ("user_agent", "expected"),
    [
        (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 QtWebEngine/6.2.1 "
            "Chrome/120 Safari/537.36",
            ("app", "chassis app"),
        ),
        (
            "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
            ("browser", "Firefox · Linux"),
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "Chrome/120 Safari/537.36 Edg/120",
            ("browser", "Edge · Windows"),
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "Version/17.0 Safari/605.1.15",
            ("browser", "Safari · macOS"),
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "Version/17.0 Mobile/15E148 Safari/604.1",
            ("browser", "Safari · iOS"),
        ),
        ("", ("browser", "Browser")),
    ],
)
def test_the_user_agent_names_the_device(user_agent: str, expected: tuple[str, str]) -> None:
    assert device_of(user_agent) == expected


def _interleaved_revoke(
    store: SessionStore,
    attacker_call,
    attacker_secret: str,
    attacker_id: str,
    now: float,
) -> None:
    """Run *attacker_call* blocked in ``_save``; revoke its session meanwhile; then let it save."""
    import threading

    entered = threading.Event()
    release = threading.Event()
    saved = threading.Event()
    original_save = store._save

    def blocking_save(sessions):  # noqa: ANN001 - the private save of the store
        if threading.current_thread().name == "attacker":
            entered.set()
            release.wait(5)
        original_save(sessions)

    store._save = blocking_save  # type: ignore[method-assign]

    attacker = threading.Thread(target=attacker_call, name="attacker")
    attacker.start()
    assert entered.wait(5)

    def revoke() -> None:
        store.revoke_id(attacker_id, now=now)
        saved.set()

    user = threading.Thread(target=revoke, name="user")
    user.start()
    saved.wait(2)  # without the lock the revoke finishes here, before the stale save
    release.set()
    attacker.join(5)
    user.join(5)

    assert not attacker.is_alive() and not user.is_alive()
    assert store.valid(attacker_secret, now=now) is False


def test_a_revoke_others_saving_late_does_not_bring_a_revoked_session_back(
    tmp_path: Path,
) -> None:
    store = SessionStore(tmp_path)
    now = 1_000_000.0
    attacker = store.create(kind="app", label="attacker", now=now)
    store.create(kind="browser", label="the person", now=now)
    attacker_id = store.id_of(attacker)
    assert attacker_id is not None

    _interleaved_revoke(
        store,
        lambda: store.revoke_others(attacker, now=now),
        attacker,
        attacker_id,
        now,
    )


def test_a_touch_saving_late_does_not_bring_a_revoked_session_back(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = 1_000_000.0
    attacker = store.create(kind="app", label="attacker", now=now - TOUCH_EVERY_S - 1)
    store.create(kind="browser", label="the person", now=now)
    attacker_id = store.id_of(attacker)
    assert attacker_id is not None

    _interleaved_revoke(
        store,
        lambda: store.touch(attacker, now=now),
        attacker,
        attacker_id,
        now,
    )
