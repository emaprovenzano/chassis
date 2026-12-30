"""Claude Code through ``claude-agent-acp``, driving the user's own ``claude``.

- the agent is ``claude-agent-acp``, installed once by chassis (``engines/adapters.py``) without the
  280 MB binary the Agent SDK ships as an optional dependency, started with
  ``CLAUDE_CODE_EXECUTABLE`` set to the ``claude`` on PATH;
- the session options (env, the ``--settings`` file, deny rules) travel in
  ``_meta.claudeCode.options`` of ``session/new`` / ``load`` / ``resume`` / ``fork``;
- the orchestrator prompt goes in ``systemPrompt`` (append) when the agent advertises it;
- the write guard is policy only: Claude Code deny rules, nothing chassis can block under bypass.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path, PurePath
from typing import Any

from ...core.pathutil import claude_absolute
from ...core.procs import group_kwargs, spawn_argv, terminate_tree
from ..acp_common import AcpStartError
from ..adapters import adapter_command
from ..base import HARNESS_DEFAULT, EngineConfig, SessionCapabilities
from ..harnesses import Harness
from ..settingsfile import (
    disabled_mcp_settings,
    flag_settings_env,
    remove_flag_settings,
    write_flag_settings,
)
from .base import HarnessProfile, ListedModel, ModelListing, denied_roots

HARNESS_ID = "claude-code"
RATE_LIMIT_KEY = "_claude/rateLimit"
#: Claude Code's own model list, from one ``initialize`` control exchange: the list ``/model``
#: shows, below the four aliases. One line in, one back: no prompt, so nothing is spent.
INITIALIZE_TIMEOUT_S = 15.0
INITIALIZE_REQUEST_ID = "chassis-models"
#: The reply carries the commands and agents too and can pass 256 KiB with many skills/plugins.
MAX_REPLY_CHARS = 4 * 1024 * 1024
MAX_LISTED_MODELS = 100
MAX_LABEL_CHARS = 200
MODEL_ID = re.compile(r"^[^\s\x00-\x1f\x7f]{1,200}$")
#: Every tool family a session without tools must not call: a rule with no argument covers all
#: uses of the tool (``Edit`` covers every editing tool, ``Read`` the search tools); an MCP rule
#: names the server.
NO_TOOLS = (
    "Bash",
    "Edit",
    "Write",
    "NotebookEdit",
    "Read",
    "Glob",
    "Grep",
    "WebFetch",
    "WebSearch",
    "Agent",
    "Task",
    "mcp__chassis",
    "mcp__chassis-mem",
    "EnterPlanMode",
)


def claude_executable(env: dict[str, str] | None = None) -> str:
    """The user's ``claude``: ``CLAUDE_CODE_EXECUTABLE`` if set (in *env*, else the process), else
    the one on PATH."""
    explicit = (env or {}).get("CLAUDE_CODE_EXECUTABLE") or os.environ.get("CLAUDE_CODE_EXECUTABLE")
    if explicit:
        return explicit
    found = shutil.which("claude")
    if found is None:
        raise AcpStartError(
            "Claude Code is not installed: chassis runs Claude through the `claude` on PATH "
            "(https://code.claude.com/docs/en/setup), then sign in with `claude`."
        )
    return found


def _claude_text(value: Any, limit: int) -> str:
    """*value* as one line of printable text, trimmed, cut to *limit* characters."""
    if not isinstance(value, str):
        return ""
    cleaned = "".join(char for char in value if char.isprintable()).strip()
    return cleaned[:limit]


def _claude_window(value: Any) -> int | None:
    """A context window in tokens, or ``None`` when the field is not a plausible count."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value <= 1_000_000_000 else None


def _claude_efforts(entry: dict[str, Any]) -> tuple[str, ...]:
    """The effort values *entry* takes, ``default`` last; empty when it takes none.

    The same shape a probe session produces, so the rest of chassis reads one list either way.
    """
    if entry.get("supportsEffort") is False:
        return ()
    levels = entry.get("supportedEffortLevels")
    if not isinstance(levels, list):
        return ()
    found = tuple(
        dict.fromkeys(
            level
            for level in levels
            if isinstance(level, str) and level and level.isprintable() and level != HARNESS_DEFAULT
        )
    )
    return (*found, HARNESS_DEFAULT) if found else ()


def parse_claude_models(reply: dict[str, Any]) -> tuple[ListedModel, ...]:
    """The models of an initialize reply's ``response.models``, in Claude's own order.

    An entry without a usable id is skipped, and a repeated id keeps its first place: the order is
    the one ``/model`` shows, aliases first and then the full ids.
    """
    entries = reply.get("models")
    if not isinstance(entries, list):
        return ()
    found: list[ListedModel] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        model_id = entry.get("value")
        if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id) or model_id in seen:
            continue
        seen.add(model_id)
        found.append(
            ListedModel(
                id=model_id,
                label=_claude_text(entry.get("displayName"), MAX_LABEL_CHARS) or model_id,
                efforts=_claude_efforts(entry),
                context_window=_claude_window(entry.get("contextWindow")),
            )
        )
        if len(found) >= MAX_LISTED_MODELS:
            break
    return tuple(found)


def _initialize_request() -> str:
    """The one control request the exchange writes: initialize only, no prompt."""
    return json.dumps(
        {
            "type": "control_request",
            "request_id": INITIALIZE_REQUEST_ID,
            "request": {"subtype": "initialize", "hooks": None},
        }
    )


def _initialize_answer(line: str) -> dict[str, Any] | None:
    """Our ``control_response``'s ``response``, or ``None`` for any other line."""
    try:
        message = json.loads(line)
    except ValueError:
        return None
    if not isinstance(message, dict) or message.get("type") != "control_response":
        return None
    response = message.get("response")
    if not isinstance(response, dict):
        return None
    if response.get("request_id") != INITIALIZE_REQUEST_ID:
        return None
    if response.get("subtype") != "success":
        return None
    answer = response.get("response")
    return answer if isinstance(answer, dict) else None


def _read_models(proc: subprocess.Popen[str]) -> ModelListing:
    """Write the request, then read until its answer or the end of the reply."""
    if proc.stdin is None or proc.stdout is None:
        return ModelListing()
    try:
        proc.stdin.write(_initialize_request() + "\n")
        proc.stdin.flush()
    except (OSError, ValueError):  # a child that is already gone
        return ModelListing()
    read = 0
    for line in proc.stdout:
        read += len(line)
        if read > MAX_REPLY_CHARS:
            break
        answer = _initialize_answer(line)
        if answer is not None:
            return ModelListing(models=parse_claude_models(answer))
    return ModelListing()


def claude_models(executable: str, env: dict[str, str]) -> ModelListing:
    """Claude Code's model list, asked in a temp dir and killed when it answered or timed out."""
    argv = spawn_argv(
        executable,
        [
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--settings",
            '{"disableAllHooks":true}',
        ],
    )
    with tempfile.TemporaryDirectory(prefix="chassis-claude-") as folder:
        try:
            proc = subprocess.Popen(  # noqa: S603 - a fixed argv, no shell
                argv,
                cwd=folder,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                **group_kwargs(),
            )
        except (OSError, ValueError):
            return ModelListing()
        timer = threading.Timer(
            INITIALIZE_TIMEOUT_S, terminate_tree, args=(proc.pid,), kwargs={"force": True}
        )
        timer.start()
        try:
            return _read_models(proc)
        finally:
            timer.cancel()
            if proc.poll() is None:
                terminate_tree(proc.pid, force=True)
            with contextlib.suppress(OSError, ValueError):
                if proc.stdin is not None:
                    proc.stdin.close()
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=5)


def endpoint_env(endpoint: str, model: str) -> dict[str, str]:
    """The env of a connection to another endpoint: the base URL and every model slot pinned.

    *model* is the one the session picked: the three ``DEFAULT_*`` slots and the subagent slot
    follow it too, so a subagent never asks the endpoint for a model it lacks.
    """
    env = {"ANTHROPIC_BASE_URL": endpoint}
    if model:
        env.update(
            {
                "ANTHROPIC_MODEL": model,
                "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
                "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
                "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
                "CLAUDE_CODE_SUBAGENT_MODEL": model,
            }
        )
    return env


def permission_rules(config: EngineConfig) -> dict[str, list[str]]:
    """Claude Code ``permissions`` rules for the session's write policy.

    ``Edit(path)`` covers every built-in editing tool. Protected paths (the project memory) and the
    user's memory are denied to everyone. A guarded session (the orchestrator) additionally gets
    an ``ask`` rule for every file: an ask rule sends each edit to chassis, whose guard refuses the
    memory files and lets every other edit reach the user
    (:func:`chassis.engines.guard.acp_denial`). Ask rules still prompt under
    ``bypassPermissions``.
    """
    if config.no_tools:
        return {"deny": list(NO_TOOLS)}
    paths = [*config.protected_paths, *denied_roots(config)]
    deny: list[str] = ["EnterPlanMode"]
    for path in paths:
        rule = f"Edit({claude_absolute(PurePath(os.path.realpath(path)))}/**)"
        if rule not in deny:
            deny.append(rule)
    rules: dict[str, list[str]] = {}
    if deny:
        rules["deny"] = deny
    if config.write_roots is not None:
        rules["ask"] = ["Edit(//**)"]
    # Folders outside the project the orchestrator reads to review its workers.
    if config.read_roots:
        allow = rules.setdefault("allow", [])
        for root in config.read_roots:
            rule = f"Read({claude_absolute(PurePath(os.path.realpath(root)))}/**)"
            if rule not in allow:
                allow.append(rule)
    return rules


def rate_limit_lines(info: dict[str, Any]) -> list[dict[str, Any]]:
    """The ``rate_limit`` lines of the adapter's rate-limit info (camelCase or snake_case).

    The adapter's info names the limit that triggered it at the top and carries the figures of
    every window in ``unifiedWindows`` (``{"five_hour": {"utilization", "resetsAt", "status"}}``);
    each window becomes one line. A plain SDK-shaped info is one line.
    """

    def pick(source: dict[str, Any], *names: str) -> Any:
        return next((source[name] for name in names if name in source), None)

    def line(kind: str, source: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "rate_limit",
            "status": pick(source, "status"),
            "rate_limit_type": kind,
            "utilization": pick(source, "utilization"),
            "resets_at": pick(source, "resetsAt", "resets_at"),
            "overage_status": pick(info, "overageStatus", "overage_status"),
            "overage_resets_at": pick(info, "overageResetsAt", "overage_resets_at"),
        }

    windows = pick(info, "unifiedWindows", "unified_windows")
    found = [
        line(kind, window)
        for kind, window in (windows.items() if isinstance(windows, dict) else ())
        if isinstance(kind, str) and isinstance(window, dict)
    ]
    kind = pick(info, "rateLimitType", "rate_limit_type")
    if not found and isinstance(kind, str):
        found.append(line(kind, info))
    return found


class ClaudeProfile(HarnessProfile):
    enforces_no_tools = True

    def __init__(self) -> None:
        self._settings_file: Path | None = None

    def command(self, config: EngineConfig, harness: Harness) -> tuple[str, tuple[str, ...]]:
        """Always the adapter: the connection's ``executable`` is the ``claude`` it drives."""
        if harness.package:
            return adapter_command(harness), harness.args
        if shutil.which(harness.command) is None:
            raise AcpStartError(
                f"{harness.command} (Node.js) is required to run Claude through ACP: "
                "install Node.js"
            )
        return harness.command, harness.args

    def connection_env(self, config: EngineConfig, harness: Harness) -> dict[str, str]:
        env = super().connection_env(config, harness)
        if config.endpoint:
            env.update(endpoint_env(config.endpoint, config.model))
        if config.executable:
            env["CLAUDE_CODE_EXECUTABLE"] = config.executable
        return env

    def list_models(self, command: str, env: dict[str, str]) -> ModelListing:
        """The 14 models ``/model`` lists, asked of the ``claude`` CLI itself.

        A connection to another endpoint keeps what its own list says: Claude's catalog is not
        that server's, and asking it would cost a process per refresh for nothing.
        """
        if env.get("ANTHROPIC_BASE_URL"):
            return ModelListing()
        try:
            executable = claude_executable(env)
        except AcpStartError:
            return ModelListing()
        return claude_models(executable, env)

    def environment(self, config: EngineConfig, env: dict[str, str]) -> dict[str, str]:
        return {
            "CLAUDE_CODE_EXECUTABLE": claude_executable(config.env),
            "npm_config_omit": "optional",
        }

    def session_params(
        self, config: EngineConfig, capabilities: SessionCapabilities
    ) -> dict[str, Any]:
        options: dict[str, Any] = {"env": dict(config.env)}
        if config.restricted:
            # No project hooks, MCP servers, statusLine, apiKeyHelper or
            # CLAUDE.md. Trusted sessions keep the adapter's own list.
            options["settingSources"] = ["user"]
        if self.model_in_params(config):
            # Claude Code takes any id or alias it knows; the ACP model option offers aliases only.
            options["model"] = config.model
        settings = self._settings(config)
        if settings is not None:
            options["settings"] = settings
        params: dict[str, Any] = {"_meta": {"claudeCode": {"options": options}}}
        if self.prompt_in_params(config, capabilities):
            params["systemPrompt"] = {
                "mode": "append",
                "content": [{"type": "text", "text": config.system_prompt_append}],
            }
        return params

    def model_in_params(self, config: EngineConfig) -> bool:
        return bool(config.model)

    def prompt_in_params(self, config: EngineConfig, capabilities: SessionCapabilities) -> bool:
        return bool(config.system_prompt_append) and capabilities.system_prompt

    def mode_id(self, mode: str, modes: tuple[str, ...]) -> str | None:
        """Claude Code advertises its modes under the chassis names."""
        return mode if mode in modes else None

    def review_mode_id(self, modes: tuple[str, ...]) -> str | None:
        """Claude Code's own reviewer mode, when the agent advertises it."""
        return "auto" if "auto" in modes else None

    def rate_limits(self, update: dict[str, Any]) -> list[dict[str, Any]]:
        meta = update.get("_meta")
        info = meta.get(RATE_LIMIT_KEY) if isinstance(meta, dict) else None
        return rate_limit_lines(info) if isinstance(info, dict) else []

    def cleanup(self) -> None:
        remove_flag_settings(self._settings_file)
        self._settings_file = None

    def _settings(self, config: EngineConfig) -> dict[str, Any] | str | None:
        """The ``--settings`` document of this session, as a path (isolated) or an object.

        Isolated sessions get a 0600 file (written once per session, removed by :meth:`cleanup`):
        env, ``apiKeyHelper`` and ``disabledMcpjsonServers``. The permission rules ride in the
        same document.
        """
        rules = permission_rules(config)
        # One memory: Claude Code's own auto memory is off in every chassis session
        # (https://code.claude.com/docs/en/memory#enable-or-disable-auto-memory).
        permissions = {"autoMemoryEnabled": False, **({"permissions": rules} if rules else {})}
        if config.isolate_settings and config.settings_dir is not None:
            session_env = flag_settings_env(config.env, {})
            if config.env.get("ANTHROPIC_BASE_URL"):
                session_env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
            if self._settings_file is None:
                self._settings_file = write_flag_settings(
                    session_env,
                    config.settings_dir,
                    api_key_helper=config.api_key_helper,
                    disabled_mcp=config.disabled_mcp,
                    extra=permissions,
                )
            return str(self._settings_file)
        return {**disabled_mcp_settings(config.disabled_mcp), **permissions}
