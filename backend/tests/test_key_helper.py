"""The key lives in the keyring (or an env variable) and reaches Claude Code through
``apiKeyHelper``; the per-session settings file carries the command, never the key."""

from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

import pytest

from chassis.cli import main
from chassis.connections import keyring_store
from chassis.connections.catalog import ConnectionCatalog
from chassis.core import logs
from chassis.engines.settingsfile import write_flag_settings

VALUE = "sk-live-never-in-a-file-0123456789"


def table(tmp_path: Path, secret: str) -> Path:
    path = tmp_path / "connections.toml"
    path.write_text(
        f"""
[connections.ds]
label = "DeepSeek"
harness = "claude-code"
models = ["deepseek-v4.1-flash"]
enabled = true
endpoint = "https://api.deepseek.com/anthropic"
[connections.ds.secret]
{secret}
""",
        encoding="utf-8",
        newline="\n",
    )
    return path


@pytest.fixture(autouse=True)
def clean_secrets():  # noqa: ANN201
    logs.clear_secrets()
    yield
    logs.clear_secrets()


def test_the_helper_prints_the_keyring_value_and_nothing_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    (tmp_path / "config" / "chassis").mkdir(parents=True)
    table(tmp_path / "config" / "chassis", 'keyring = "ds"')
    keyring_store.set("ds", VALUE)

    code = main(["key-helper", "ds"])

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == VALUE + "\n"
    assert captured.err == ""


def test_the_helper_exits_one_with_a_message_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    (tmp_path / "config" / "chassis").mkdir(parents=True)
    table(tmp_path / "config" / "chassis", 'keyring = "ds"')

    assert main(["key-helper", "ds"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""  # nothing on stdout: Claude Code would use it as the key
    assert "no key" in captured.err

    assert main(["key-helper", "nope"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown connection" in captured.err


def test_the_settings_file_carries_the_helper_and_no_key(tmp_path: Path) -> None:
    catalog = ConnectionCatalog(table(tmp_path, 'keyring = "ds"'))
    keyring_store.set("ds", VALUE)
    profile = catalog.get("ds")
    helper = catalog.api_key_helper(profile)
    assert helper is not None

    path = write_flag_settings(
        {"ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic"},
        tmp_path / "state",
        api_key_helper=helper,
    )

    body = path.read_text(encoding="utf-8")
    document = json.loads(body)
    assert VALUE not in body
    assert document["apiKeyHelper"].endswith("key-helper ds")
    first = shlex.split(document["apiKeyHelper"], posix=os.name != "nt")[0].strip('"')
    assert Path(first).is_absolute()  # an absolute interpreter, no PATH
    assert document["env"] == {"ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic"}
    # the helper is a shell command line: the connection id is quoted, the key never appears
    assert "-P -m chassis key-helper" in document["apiKeyHelper"]


def test_a_command_connections_settings_file_carries_the_command_and_no_key(tmp_path: Path) -> None:
    """Claude Code runs the user's command; the file holds no value."""
    path = tmp_path / "connections.toml"
    path.write_text(
        '[connections.cmd]\nharness = "claude-code"\nmodels = ["m"]\n'
        'endpoint = "https://cmd.example.test/anthropic"\n'
        '[connections.cmd.secret]\ncommand = "printenv E2E_GATEWAY_KEY"\n',
        encoding="utf-8",
        newline="\n",
    )
    catalog = ConnectionCatalog(path)
    profile = catalog.get("cmd")
    helper = catalog.api_key_helper(profile)
    assert helper == "printenv E2E_GATEWAY_KEY"

    settings = write_flag_settings(
        {"ANTHROPIC_BASE_URL": "https://cmd.example.test/anthropic"},
        tmp_path / "state",
        api_key_helper=helper,
    )
    document = json.loads(settings.read_text(encoding="utf-8"))
    assert document["apiKeyHelper"] == "printenv E2E_GATEWAY_KEY"
    assert "sk-" not in settings.read_text(encoding="utf-8")


def test_an_insecure_keyring_backend_counts_as_no_keyring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clear-text backend must never be used, not even as a fallback."""
    import keyring

    class Plaintext:
        def get_password(self, service: str, username: str) -> str | None:
            return None

    Plaintext.__module__ = "keyrings.alt.file"

    monkeypatch.delenv(keyring_store.BACKEND_ENV, raising=False)
    monkeypatch.delenv("CHASSIS_TEST_ROOT", raising=False)
    monkeypatch.setattr(keyring, "get_keyring", lambda: Plaintext())

    state = keyring_store.available()
    available, reason = state.available, state.reason
    assert available is False
    assert "keyring" in (reason or "")


def test_the_helper_command_is_quoted_for_cmd_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """cmd.exe knows double quotes only; they are fine for Git Bash too."""
    from types import SimpleNamespace

    from chassis.connections import connection as profiles

    monkeypatch.setattr(profiles, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(profiles.sys, "executable", "C:\\Program Files\\Python\\python.exe")
    assert profiles.key_helper_command("ds") == (
        '"C:\\Program Files\\Python\\python.exe" -P -m chassis key-helper ds'
    )
    monkeypatch.setattr(profiles.sys, "executable", "D:\\a\\chassis\\python.exe")
    assert (
        profiles.key_helper_command("ds")
        == '"D:\\a\\chassis\\python.exe" -P -m chassis key-helper ds'
    )
