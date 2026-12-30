"""OpenCode: its permissions travel inline in the process environment; its models come from its
own API (sections and names as its picker shows them), else from ``opencode models``."""

from __future__ import annotations

import json
import re
import subprocess
import time
from typing import Any

from ...core import userdirs
from ...core.procs import resolve_executable, spawn_argv
from ..base import EngineConfig
from . import opencode_policy as policy
from .base import HarnessProfile, ListedModel, ModelListing, denied_roots

LIST_TIMEOUT_S = 60.0
#: The section OpenCode's own dialog gives the free models of its ``opencode`` provider.
FREE_SECTION = "Free"
#: ``opencode api`` talks to the agent's own local service: a slow answer is a starting one.
API_TIMEOUT_S = 10.0
#: The service may still be starting when chassis asks: try again a few seconds.
API_ATTEMPTS = 3
API_RETRY_S = 2.0
MAX_OUTPUT_CHARS = 1_000_000
MAX_LISTED = 2000
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")


class OpenCodeProfile(HarnessProfile):
    #: The policy travels in the environment (``policy.ENV_VAR``).
    mode_at_start = True
    enforces_no_tools = True

    def environment(self, config: EngineConfig, env: dict[str, str]) -> dict[str, str]:
        """The inline permission policy, process-local: no ``opencode.json`` is read or written.

        An inherited ``OPENCODE_CONFIG_CONTENT`` is merged (our permission keys win).
        """
        roots = config.write_roots or ()
        meta_dir = (
            config.protected_paths[0].parent
            if config.protected_paths
            else roots[0]
            if roots
            else None
        )
        extra = {
            policy.ENV_VAR: policy.config_content(
                config.permission_mode,
                env.get(policy.ENV_VAR),
                kind=config.kind,
                meta_dir=meta_dir,
                cwd=config.cwd,
                read_roots=config.read_roots,
                own_roots=config.own_roots,
                denied_roots=denied_roots(config),
                disabled_mcp=config.disabled_mcp,
                no_tools=config.no_tools,
                restricted=config.restricted,
            )
        }
        if config.restricted:
            # OpenCode 2.4.5 then loads no opencode.json, .opencode/ plugin or
            # project permission rule. The inline document above still applies.
            extra["OPENCODE_DISABLE_PROJECT_CONFIG"] = "1"
        return extra

    def list_models(self, command: str, env: dict[str, str]) -> ModelListing:
        """OpenCode's own list, as its picker shows it.

        ``GET /api/model`` gives each model's id, name and provider; ``GET /api/provider`` the
        provider's name, which is the section ("OpenCode Go", "<account> / OpenCode"). ``opencode
        models`` stays as the fallback when the API does not answer.
        """
        listed = _api_models(command)
        if listed:
            return ModelListing(models=listed)
        return _command_models(command)


def _run_json(command: str, path: str) -> Any:
    """``opencode api GET <path>``: its ``data``, or ``None`` when it does not answer."""
    try:
        completed = subprocess.run(
            spawn_argv(resolve_executable(command), ["api", "GET", path]),
            timeout=API_TIMEOUT_S,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if completed.returncode != 0:
        return None
    try:
        payload: Any = json.loads((completed.stdout or "")[:MAX_OUTPUT_CHARS])
    except ValueError:
        return None
    return payload.get("data") if isinstance(payload, dict) else None


def _is_free(row: dict[str, Any]) -> bool:
    """``vn()`` of OpenCode 2.4.4: a cost list that is not empty and costs nothing to input."""
    cost = row.get("cost")
    return (
        isinstance(cost, list)
        and len(cost) > 0
        and all(isinstance(entry, dict) and entry.get("input") == 0 for entry in cost)
    )


def _tui_rank(row: dict[str, Any], provider_names: dict[str, str]) -> tuple[int, str, int]:
    """The provider/model order of OpenCode's "Search models" dialog.

    Read in the OpenCode 2.4.4 binary on 2026-12-04, helpers ``li()`` and ``vn()`` (the dialog's
    "Search models" model list): ``opencode-go`` first, then ``opencode``, then every other
    provider by its display name; inside one provider free models first. The sort is stable, so
    ties keep the ``GET /api/model`` order.
    """
    provider = row.get("providerID")
    rank = 0 if provider == "opencode-go" else 1 if provider == "opencode" else 2
    name = provider_names.get(provider, provider) if isinstance(provider, str) else ""
    return (rank, name.casefold(), 0 if _is_free(row) else 1)


def _api_models(command: str) -> tuple[ListedModel, ...]:
    """The models of ``GET /api/model``, ordered as OpenCode's own dialog orders them.

    The service may still be starting when chassis asks: a call that does not answer is tried
    again for a few seconds before the command fallback.
    """
    data: Any = None
    providers: Any = None
    for attempt in range(API_ATTEMPTS):
        if data is None:
            data = _run_json(command, "/api/model")
        if data is not None and providers is None:
            providers = _run_json(command, "/api/provider")
        if data is not None and providers is not None:
            break
        if attempt + 1 < API_ATTEMPTS:
            time.sleep(API_RETRY_S)
    if not isinstance(data, list) or not data:
        return ()
    sections: dict[str, str] = {}
    if isinstance(providers, list):
        for provider in providers:
            if not isinstance(provider, dict):
                continue
            provider_id = provider.get("id")
            name = provider.get("name")
            if isinstance(provider_id, str) and isinstance(name, str) and name:
                sections[provider_id] = name
    found: list[ListedModel] = []
    seen: set[str] = set()
    rows = [row for row in data if isinstance(row, dict)]
    for row in sorted(rows, key=lambda item: _tui_rank(item, sections)):
        if row.get("status") == "deprecated":
            continue
        model_id = row.get("modelID") or row.get("id")
        provider_id = row.get("providerID")
        if not isinstance(model_id, str) or not isinstance(provider_id, str):
            continue
        full = f"{provider_id}/{model_id}"
        if not MODEL_ID.fullmatch(full) or full in seen:
            continue
        name = row.get("name")
        # The free models of provider `opencode` are a "Free" section at the end of the dialog.
        section = (
            FREE_SECTION
            if provider_id == "opencode" and _is_free(row)
            else sections.get(provider_id, provider_id)
        )
        found.append(
            ListedModel(
                id=full,
                label=name if isinstance(name, str) and name else "",
                section=section,
            )
        )
        seen.add(full)
        if len(found) >= MAX_LISTED:
            break
    # The dialog lists the "Free" section last; the rest keeps the order above.
    free = [row for row in found if row.section == FREE_SECTION]
    return tuple(row for row in found if row.section != FREE_SECTION) + tuple(free)


def _command_models(command: str) -> ModelListing:
    """``opencode models``: the ``provider/model`` ids, bounded; empty when it fails."""
    try:
        completed = subprocess.run(
            spawn_argv(resolve_executable(command), ["--standalone", "models"]),
            timeout=LIST_TIMEOUT_S,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=userdirs.neutral_dir(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return ModelListing(fallback=True)
    if completed.returncode != 0:
        return ModelListing(fallback=True)
    found = parse_models((completed.stdout or "")[:MAX_OUTPUT_CHARS])
    return ModelListing(models=tuple(ListedModel(id=model) for model in found), fallback=True)


def parse_models(text: str) -> tuple[str, ...]:
    """The first word of each line that looks like ``provider/model``, once each."""
    models: list[str] = []
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        candidate = words[0]
        if "/" in candidate and MODEL_ID.fullmatch(candidate) and candidate not in models:
            models.append(candidate)
            if len(models) >= MAX_LISTED:
                break
    return tuple(models)
