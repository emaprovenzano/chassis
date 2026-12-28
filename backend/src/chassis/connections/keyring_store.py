"""The OS keyring as the store for a connection's key.

The key itself never goes into a file: ``connections.toml`` keeps a reference
(``secret = { keyring = "<connection id>" }``) and the value lives in the OS keyring, service
``chassis``, username = the connection id. That is the macOS Keychain, the Windows Credential
Manager or the Linux Secret Service.

A backend that stores secrets in clear text is refused as if there were none: ``keyrings.alt``
(PlaintextKeyring and friends), ``keyring.backends.fail`` and ``keyring.backends.null``. A backend
that cannot answer a read (a locked or missing Secret Service) counts as unavailable too, which is
what the UI shows.

Tests never touch the real one: ``CHASSIS_KEYRING=memory`` selects an in-memory backend, and while
``CHASSIS_TEST_ROOT`` is set the memory backend is the only one allowed.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import userdirs

SERVICE = "chassis"
#: ``memory`` selects the in-memory backend (tests only); anything else means "the OS keyring".
BACKEND_ENV = "CHASSIS_KEYRING"
MEMORY = "memory"
PROBE_USER = "__chassis_probe__"
CONNECTION_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

INSECURE_MODULES = (
    "keyrings.alt",  # PlaintextKeyring and the other clear-text backends
    "keyring.backends.fail",
    "keyring.backends.null",
)


#: Why the keyring cannot be used: the module is not installed (a stale editable
#: install), there is no backend at all, the only one stores clear text, or a read failed.
MODULE_MISSING = "module_missing"
NO_BACKEND = "no_backend"
INSECURE_BACKEND = "insecure_backend"
UNREACHABLE = "unreachable"


class KeyringUnavailable(RuntimeError):
    """There is no usable keyring backend on this machine."""


@dataclass(frozen=True)
class KeyringAvailability:
    """What the UI needs to say the right line: available, else why not (never a value)."""

    available: bool
    kind: str | None = None
    reason: str | None = None


class _MemoryKeyring:
    """The test backend: a dict, and a small file shared with the probe child.

    A real keyring is a system service, so a child process reads what the server wrote. The
    in-memory backend lives in the process, so under ``CHASSIS_TEST_ROOT`` it also keeps its
    entries in a file inside that root: same behaviour across processes, still never the user's
    files (the test root is a temporary directory).
    """

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def _path(self) -> Path | None:
        root = os.environ.get(userdirs.TEST_ROOT_ENV, "").strip()
        return Path(root) / "keyring.json" if root else None

    def _load(self) -> None:
        path = self._path()
        if path is None:
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(key, str) and isinstance(value, str):
                    service, _, username = key.partition("\x00")
                    self.values[(service, username)] = value

    def _save(self) -> None:
        path = self._path()
        if path is None:
            return
        body = {
            f"{service}\x00{username}": value for (service, username), value in self.values.items()
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body), encoding="utf-8")
            path.chmod(0o600)
        except OSError:
            pass

    def get_password(self, service: str, username: str) -> str | None:
        self._load()
        return self.values.get((service, username))

    def set_password(self, service: str, username: str, value: str) -> None:
        self._load()
        self.values[(service, username)] = value
        self._save()

    def delete_password(self, service: str, username: str) -> None:
        self._load()
        self.values.pop((service, username), None)
        self._save()


_MEMORY = _MemoryKeyring()


def reset() -> None:
    """Forget every entry of the in-memory backend (tests only; the real keyring is untouched)."""
    if _wants_memory():
        _MEMORY.values.clear()
        path = _MEMORY._path()
        if path is not None:
            with contextlib.suppress(OSError):
                path.unlink()


def _wants_memory() -> bool:
    return os.environ.get(BACKEND_ENV, "").strip().lower() == MEMORY


def _backend() -> Any:
    """The backend to use: the in-memory one in tests, else the OS keyring's."""
    if _wants_memory():
        return _MEMORY
    import keyring  # imported here: the import itself probes the machine

    chosen = keyring.get_keyring()
    chain = getattr(chosen, "backends", None)
    candidates = list(chain) if chain else [chosen]
    for candidate in candidates:
        if not _insecure(candidate):
            return candidate
    raise KeyringUnavailable(INSECURE_BACKEND)


def _insecure(backend: Any) -> bool:
    module = type(backend).__module__ or ""
    return any(module == name or module.startswith(name + ".") for name in INSECURE_MODULES)


def available() -> KeyringAvailability:
    """Whether a key can be stored here, and which kind of problem stops it (never a value).

    The kinds are what the UI translates: ``module_missing`` means the Python package
    was never installed (a stale editable install, so the line says how to fix it), ``no_backend``
    means this machine has no keyring, ``insecure_backend`` means the only one stores clear text,
    ``unreachable`` means a read failed (a locked Secret Service).
    """
    if os.environ.get(userdirs.TEST_ROOT_ENV, "").strip() and not _wants_memory():
        # A test environment must never reach the real keyring.
        raise userdirs.TestIsolationError(
            f"{userdirs.TEST_ROOT_ENV} is set but {BACKEND_ENV} is not {MEMORY!r}"
        )
    try:
        backend = _backend()
    except ImportError as exc:
        return KeyringAvailability(False, MODULE_MISSING, str(exc) or "no module named keyring")
    except KeyringUnavailable as exc:
        kind = str(exc) or NO_BACKEND
        return KeyringAvailability(
            False,
            kind if kind in (NO_BACKEND, INSECURE_BACKEND) else NO_BACKEND,
            "no usable keyring backend on this system (a clear-text backend is not accepted)",
        )
    except Exception as exc:  # noqa: BLE001 - any backend error means unavailable
        return KeyringAvailability(False, NO_BACKEND, str(exc) or "the keyring is not reachable")
    try:
        backend.get_password(SERVICE, PROBE_USER)
    except Exception as exc:  # noqa: BLE001 - a locked or missing Secret Service
        return KeyringAvailability(False, UNREACHABLE, str(exc) or "the keyring refused a read")
    return KeyringAvailability(True)


def check_id(connection_id: str) -> str:
    if not CONNECTION_ID.fullmatch(connection_id):
        raise ValueError(f"invalid connection id for a keyring entry: {connection_id!r}")
    return connection_id


def get(connection_id: str) -> str | None:
    """The stored key, or ``None``; never logged by this module."""
    value = _backend().get_password(SERVICE, check_id(connection_id))
    return value or None


def set(connection_id: str, value: str) -> None:  # noqa: A001 - a tiny store, "set" reads well
    """Store (or replace) the key of *connection_id*."""
    if not value:
        raise ValueError("an empty key is not stored")
    _backend().set_password(SERVICE, check_id(connection_id), value)


def delete(connection_id: str) -> bool:
    """Remove the key of *connection_id*; ``True`` when something was there."""
    try:
        had = get(connection_id) is not None
        _backend().delete_password(SERVICE, check_id(connection_id))
    except Exception:  # noqa: BLE001 - a keyring that cannot delete is not an error here
        return False
    return had
