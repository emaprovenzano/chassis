"""The short-lived child that is the only thing to see a connection's key .

The principle: chassis keeps no key. ``connections.toml`` holds a
reference only — the OS keyring, or a command the user wrote — and the long-running server never
resolves it. Two short-lived processes ever see a value: Claude Code's ``apiKeyHelper`` (the
``chassis key-helper`` for a keyring connection, or the user's own command) and this probe, which
resolves the key itself, makes one HTTP request and prints only the result JSON.

Run as ``python -m chassis provider-probe {models,test,status,balance}``: the request goes on
stdin as JSON, one JSON object comes back on stdout. The server never logs the request.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

from ..core import userdirs
from ..core.procs import WINDOWS, python_module
from . import keyring_store

MODELS_TIMEOUT_S = 10.0
TEST_TIMEOUT_S = 10.0
BALANCE_TIMEOUT_S = 5.0
COMMAND_TIMEOUT_S = 15.0
FACTS_TIMEOUT_S = 120.0
MAX_ANSWER = 8 * 1024 * 1024  # a list of models is far smaller
CHILD_TIMEOUT_S = 150.0
DEEPSEEK_BALANCE_URL = "https://api.deepseek.com/user/balance"
BALANCE_CURRENCY = "USD"
#: A command the user wrote may print a value with a trailing newline; nothing else is trimmed.
MAX_KEY_CHARS = 16_384
UNSET_VARIABLE = re.compile(r"%[^%\s]+%")


#: Why a key could not be resolved, as a code the UI translates. The raw text of the
#: failure travels in ``details`` only: no English sentence reaches the user's language.
FAILED = "failed"
COMMAND_EMPTY = "command_empty"
COMMAND_FAILED = "command_failed"
NO_KEY = "no_key"
MODULE_MISSING = "module_missing"
KEYRING_UNAVAILABLE = "keyring_unavailable"


class KeyMissing(RuntimeError):
    """No key could be resolved: nothing to send, and a code the UI turns into one sentence."""

    def __init__(self, code: str, details: str | None = None) -> None:
        super().__init__(details or code)
        self.code = code
        self.details = details


# -- the parent side ------------------------------------------------------


def run_probe(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Run the probe in a child process and return its result; the key never comes back."""
    request = json.dumps({**payload, "action": action})
    try:
        completed = subprocess.run(
            python_module("chassis", "provider-probe", action),
            input=request,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CHILD_TIMEOUT_S,
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"the probe could not start: {exc}", "case": "failed"}
    line = (completed.stdout or "").strip().splitlines()
    if not line:
        detail = (completed.stderr or "").strip().splitlines()
        return {
            "ok": False,
            "error": "the probe printed nothing" + (f": {detail[-1]}" if detail else ""),
            "case": "failed",
        }
    try:
        result = json.loads(line[-1])
    except ValueError:
        return {
            "ok": False,
            "error": "the probe printed something that is not JSON",
            "case": "failed",
        }
    return result if isinstance(result, dict) else {"ok": False, "error": "bad probe answer"}


# -- the child side -------------------------------------------------------


def main(action: str) -> int:
    """Read the request on stdin, print the result JSON, never the key."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps({"ok": False, "error": "the request is not JSON", "case": "failed"}))
        return 0
    handlers = {
        "models": models,
        "test": test,
        "status": status,
        "balance": balance,
        "harness": harness_facts,
    }
    handler = handlers.get(action)
    if handler is None:
        print(json.dumps({"ok": False, "case": "failed", "details": f"unknown probe {action!r}"}))
        return 0
    try:
        result = handler(payload if isinstance(payload, dict) else {})
    except KeyMissing as exc:
        result = {"ok": False, "case": exc.code, "details": exc.details}
    except Exception as exc:  # noqa: BLE001 - one plain line, never a traceback on stdout
        result = {"ok": False, "case": FAILED, "details": str(exc) or "the probe failed"}
    print(json.dumps(result))
    return 0


def models(payload: dict[str, Any]) -> dict[str, Any]:
    """The models an endpoint lists: ``<base>/v1/models``, then the origin on 404."""
    base_url = _base_url(payload)
    key = resolve_key(payload)
    base = base_url.rstrip("/")
    urls = [base + "/v1/models"]
    origin = _origin(base) + "/v1/models"
    if origin != urls[0]:
        urls.append(origin)
    status: int | None = None
    payload_body: Any = None
    error: str | None = None
    for index, url in enumerate(urls):
        status, payload_body, error = _get(url, _auth_headers(key), MODELS_TIMEOUT_S)
        if status is None:
            return {"ok": False, "case": "unreachable", "details": error or None}
        if status in (401, 403):
            return {
                "ok": False,
                "status": status,
                "case": "key_refused",
                "details": _error_text(payload_body) or error,
            }
        if status == 200:
            found = _model_ids(payload_body)
            return {"ok": True, "listing": bool(found), "models": found, "status": status}
        if 300 <= status < 400:
            return {"ok": False, "status": status, "case": "redirected", "details": error}
        if status != 404 or index == len(urls) - 1:
            return {
                "ok": True,
                "listing": False,
                "status": status,
                "details": _error_text(payload_body) or error,
            }
    return {"ok": True, "listing": False, "status": status}


def test(payload: dict[str, Any]) -> dict[str, Any]:
    """One ``max_tokens: 1`` request: one sentence per outcome."""
    base_url = _base_url(payload)
    model = str(payload.get("model") or "").strip()
    if not model:
        return {"ok": False, "case": "no_model"}
    key = resolve_key(payload)
    url = base_url.rstrip("/") + "/v1/messages"
    status, error = _post(url, _auth_headers(key), _test_payload(model), TEST_TIMEOUT_S)
    if status is None:
        return {"ok": False, "case": "unreachable", "details": error}
    if status in (401, 403):
        return {"ok": False, "status": status, "case": "key_refused", "details": error}
    if 300 <= status < 400:
        return {"ok": False, "status": status, "case": "redirected", "details": error}
    if status in (404, 400) and error and "model" in error.lower():
        return {"ok": False, "status": status, "case": "unknown_model", "details": error}
    if status == 404:
        return {"ok": False, "status": status, "case": "wrong_address", "details": error}
    if status < 400:
        return {"ok": True, "status": status, "case": "ok"}
    return {"ok": False, "status": status, "case": "failed", "details": error}


def status(payload: dict[str, Any]) -> dict[str, Any]:
    """Whether the key can be resolved right now; the value never leaves this process."""
    try:
        resolve_key(payload)
    except KeyMissing as exc:
        return {"ok": False, "case": exc.code, "details": exc.details}
    return {"ok": True, "case": None, "details": None}


def balance(payload: dict[str, Any]) -> dict[str, Any]:
    """The DeepSeek balance of one connection, read with its own key reference ."""
    key = resolve_key(payload)
    url = str(payload.get("url") or DEEPSEEK_BALANCE_URL)
    status_code, body, error = _get(
        url,
        {"authorization": f"Bearer {key}", "accept": "application/json"},
        BALANCE_TIMEOUT_S,
    )
    if status_code != 200:
        return {"ok": False, "case": "failed", "details": error or f"HTTP {status_code}"}
    value = _usd_balance(body)
    if value is None:
        return {"ok": False, "case": "failed", "details": "unexpected balance payload"}
    return {"ok": True, "balance_usd": value}


def harness_facts(payload: dict[str, Any]) -> dict[str, Any]:
    """What a harness advertises, read from the agent itself: no prompt, no tokens.

    The child resolves the connection's key variables here, so the server never holds them.
    """
    from ..engines.harnesses import load_harnesses
    from ..engines.probe import probe, probe_dir

    harness = load_harnesses().find(str(payload.get("harness") or ""))
    if harness is None:
        return {"ok": False, "case": FAILED, "details": "unknown harness"}
    env: dict[str, str] = {}
    secrets: tuple[str, ...] = ()
    connection = _connection(payload)
    if connection is not None:
        from .catalog import ConnectionCatalog

        runtime = ConnectionCatalog().runtime(connection)
        env, secrets = runtime.env, runtime.secrets
    facts = asyncio.run(
        asyncio.wait_for(
            probe(
                harness,
                env,
                probe_dir(),
                executable=payload.get("executable") or None,
                args=tuple(str(a) for a in payload.get("args") or ()),
                config_dir=payload.get("config_dir") or None,
                endpoint=payload.get("endpoint") or None,
                wanted=tuple(str(m) for m in payload.get("wanted") or ()),
                secrets=secrets,
            ),
            timeout=FACTS_TIMEOUT_S,
        )
    )
    return {"ok": True, **facts.as_dict()}


# -- the key itself -------------------------------------------------------


def resolve_key(payload: dict[str, Any]) -> str:
    """The key of this request: the pasted one, the keyring entry, or the user's own command."""
    pasted = payload.get("key")
    if isinstance(pasted, str) and pasted.strip():
        return pasted.strip()
    secret = payload.get("secret")
    secret = secret if isinstance(secret, dict) else {}
    keyring = secret.get("keyring")
    if isinstance(keyring, str) and keyring:
        try:
            value = keyring_store.get(keyring)
        except ImportError as exc:
            raise KeyMissing(MODULE_MISSING, str(exc) or "no module named keyring") from None
        except Exception as exc:  # noqa: BLE001 - an unreachable keyring has no key
            raise KeyMissing(
                KEYRING_UNAVAILABLE, str(exc) or "the keyring cannot be read"
            ) from None
        if not value:
            raise KeyMissing(NO_KEY, "the system keyring has no key for this connection")
        return value
    command = secret.get("command")
    if isinstance(command, str) and command.strip():
        return _run_command(command.strip())
    raise KeyMissing(NO_KEY, "no key is configured for this connection")


def _run_command(command: str) -> str:
    """The user's own command, run here and only here; its output is the key."""
    try:
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=COMMAND_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise KeyMissing(COMMAND_FAILED, f"the command could not run: {exc}") from None
    value = (completed.stdout or "").strip()
    if completed.returncode != 0:
        tail = (completed.stderr or "").strip().splitlines()
        detail = tail[-1][:200] if tail else f"exit {completed.returncode}"
        raise KeyMissing(COMMAND_FAILED, detail)
    if not value or (WINDOWS and UNSET_VARIABLE.fullmatch(value)):
        # ``cmd /c echo %NAME%`` prints ``%NAME%`` itself when the variable does not exist.
        tail = (completed.stderr or "").strip().splitlines()
        raise KeyMissing(COMMAND_EMPTY, tail[-1][:200] if tail else "the command printed nothing")
    if len(value) > MAX_KEY_CHARS:
        raise KeyMissing(COMMAND_FAILED, "the command printed far too much: that is not a key")
    return value


def _connection(payload: dict[str, Any]) -> Any:
    connection_id = payload.get("connection")
    if not isinstance(connection_id, str) or not connection_id:
        return None
    from .catalog import ConnectionCatalog
    from .connection import UnknownConnection

    try:
        return ConnectionCatalog().get(connection_id)
    except (UnknownConnection, Exception):  # noqa: BLE001 - an unreadable table has no connection
        return None


# -- HTTP, shared by every probe -----------------------------------------


def _base_url(payload: dict[str, Any]) -> str:
    base_url = str(payload.get("base_url") or "").strip()
    if not base_url:
        raise KeyMissing(FAILED, "a base URL is required")
    return base_url


def _auth_headers(key: str) -> dict[str, str]:
    return {
        "content-type": "application/json",
        "anthropic-version": "2023-06-01",
        "authorization": f"Bearer {key}",
        "x-api-key": key,
    }


def _test_payload(model: str) -> bytes:
    return json.dumps(
        {
            "model": model,
            "max_tokens": 1,
            "messages": [{"role": "user", "content": "hi"}],
        }
    ).encode("utf-8")


def _model_ids(payload: Any) -> list[str]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    found: list[str] = []
    for row in rows:
        model_id = row.get("id") if isinstance(row, dict) else None
        if isinstance(model_id, str) and model_id and model_id not in found:
            found.append(model_id)
    return found


def _error_text(payload: Any) -> str | None:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str):
                return message
        if isinstance(error, str):
            return error
        message = payload.get("message")
        if isinstance(message, str):
            return message
    return None


def _usd_balance(payload: Any) -> float | None:
    if not isinstance(payload, dict):
        return None
    infos = payload.get("balance_infos")
    if not isinstance(infos, list):
        return None
    for info in infos:
        if not isinstance(info, dict) or info.get("currency") != BALANCE_CURRENCY:
            continue
        value = info.get("total_balance")
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            continue
        try:
            return float(value)
        except ValueError:
            continue
    return None


def _origin(url: str) -> str:
    scheme, _, rest = url.partition("://")
    if not rest:
        return url
    return f"{scheme}://{rest.split('/', 1)[0]}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: urllib then raises an ``HTTPError`` with the 3xx code."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


#: A request that carries a key never leaves the address the person configured.
_OPENER = urllib.request.build_opener(_NoRedirect)


def _redirect_sentence(exc: urllib.error.HTTPError) -> str:
    return f"the server redirects to {exc.headers.get('location') or 'another address'}"


def _post(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> tuple[int | None, str | None]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, None
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            return exc.code, _redirect_sentence(exc)
        text = ""
        try:
            text = exc.read(4096).decode("utf-8", "replace")[:400]
        except Exception:  # noqa: BLE001 - never let a body read fail the answer
            text = ""
        return exc.code, _error_text(_loads(text)) or text or None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, str(getattr(exc, "reason", exc)) or None


def _get(url: str, headers: dict[str, str], timeout: float) -> tuple[int | None, Any, str | None]:
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            data = response.read(MAX_ANSWER + 1)
            if len(data) > MAX_ANSWER:
                return response.status, None, "the answer is too large"
            text = data.decode("utf-8", "replace")
            return response.status, _loads(text), None
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            return exc.code, None, _redirect_sentence(exc)
        text = ""
        try:
            text = exc.read(4096).decode("utf-8", "replace")[:400]
        except Exception:  # noqa: BLE001
            text = ""
        return exc.code, _loads(text), _error_text(_loads(text)) or text or None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, None, str(getattr(exc, "reason", exc)) or None


def _loads(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None
