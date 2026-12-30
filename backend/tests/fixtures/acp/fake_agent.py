#!/usr/bin/env python3
"""A fake ACP v1 agent for chassis tests: JSON-RPC 2.0 over stdio, no network, no real model.

The prompt text selects the behaviour, so a test drives it through the real engine:

- ``hello``: text, a tool call and its result, a plan, a usage update and a notice
- ``permission``: a tool call asking ``session/request_permission`` with three options
- ``codex-*``: Codex's permission sequences (tool call announced before the request)
- ``cancel``: works until ``session/cancel`` arrives, then answers ``cancelled``
- ``slow-cancel``: same, but it never answers the cancel (the engine has to stop it)
- ``fs``: asks the client for ``fs/read_text_file``, ``terminal/create`` and an elicitation
- ``env``: answers with the ``FAKE_ACP_KEY`` value it received in its environment
- ``endpoint-env``: answers with the endpoint, model and config dir variables of its environment
- ``error:<message>``: answers the prompt with a JSON-RPC error and stays alive
- ``mode-update:<mode>``: announces a ``current_mode_update`` and answers
- ``config-mode:<mode>``: announces a ``config_option_update`` with that mode option value
- ``explode``: writes a secret to stderr and exits without answering

Environment switches: ``FAKE_ACP_LOAD`` (advertise ``session/load``), ``FAKE_ACP_RESUME``
(advertise ``session/resume``), ``FAKE_ACP_AUTH`` (fail ``session/new`` with -32000),
``FAKE_ACP_FORK``, ``FAKE_ACP_SYSPROMPT``, ``FAKE_ACP_NO_PLAN``, ``FAKE_ACP_NO_MODEL``,
``FAKE_ACP_NO_EFFORT``, ``FAKE_ACP_COMMANDS`` (send available_commands_update after session/new),
``FAKE_ACP_AUTO_FALLBACK`` (on ``session/set_mode`` with ``auto``, announce ``current_mode_update``
and a ``mode`` ``config_option_update`` with that value before answering),
``FAKE_ACP_IMAGE`` (advertise ``promptCapabilities.image``).
Every received message and every agent→client answer is appended as one JSON line to
``CHASSIS_FAKE_ACP_LOG``.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

LOG_PATH = os.environ.get("CHASSIS_FAKE_ACP_LOG", "")
SESSION_ID = "fake-acp-session"
MODEL_VALUES = (("fake-model-1", "Fake One"), ("fake-model-2", "Fake Two"))
EFFORT_VALUES = (("low", "Low"), ("medium", "Medium"), ("high", "High"))
PENDING: dict[int, dict[str, Any]] = {}
NEXT_CLIENT_ID = 1000
EFFORT_ADDED = False


def record(entry: dict[str, Any]) -> None:
    if not LOG_PATH:
        return
    with open(LOG_PATH, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def notify(method: str, params: dict[str, Any]) -> None:
    send({"jsonrpc": "2.0", "method": method, "params": params})


def respond(request_id: Any, result: dict[str, Any] | None = None) -> None:
    send({"jsonrpc": "2.0", "id": request_id, "result": result or {}})


def error(request_id: Any, code: int, message: str) -> None:
    send({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def update(payload: dict[str, Any]) -> None:
    notify("session/update", {"sessionId": SESSION_ID, "update": payload})


def text_update(text: str) -> None:
    update(
        {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": text},
        }
    )


def call_client(method: str, params: dict[str, Any]) -> dict[str, Any]:
    """Send an agent→client request and wait for its answer."""
    global NEXT_CLIENT_ID
    NEXT_CLIENT_ID += 1
    request_id = NEXT_CLIENT_ID
    send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
    for raw in sys.stdin:
        if not raw.strip():
            continue
        message = json.loads(raw)
        record({"recv": message})
        if message.get("id") == request_id and "method" not in message:
            record({"client_response": method, **message})
            return message
    return {}


def modes() -> dict[str, Any]:
    custom = os.environ.get("FAKE_ACP_MODES")
    if custom is not None:
        ids = [part.strip() for part in custom.split(",") if part.strip()]
        current = os.environ.get("FAKE_ACP_CURRENT_MODE", ids[0] if ids else "build")
        return {
            "currentModeId": current,
            "availableModes": [{"id": item, "name": item} for item in ids],
        }
    available = [{"id": "build", "name": "Build"}]
    if os.environ.get("FAKE_ACP_CLAUDE_MODES"):
        available.append({"id": "acceptEdits", "name": "Accept Edits"})
    if not os.environ.get("FAKE_ACP_NO_PLAN"):
        available.append({"id": "plan", "name": "Plan"})
    current = os.environ.get("FAKE_ACP_CURRENT_MODE", "build")
    return {"currentModeId": current, "availableModes": available}


def response_modes() -> dict[str, Any] | None:
    """OpenCode advertises the mode as a config option, not as ``modes``."""
    return None if os.environ.get("FAKE_ACP_MODE_OPTION") else modes()


def mode_config_option(value: str) -> dict[str, Any]:
    """The ``mode`` config option announcing *value*."""
    available = [
        {"value": item["id"], "name": item.get("name") or item["id"]}
        for item in modes().get("availableModes") or ()
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
    ]
    if not any(item["value"] == value for item in available):
        available.append({"value": value, "name": value})
    return {
        "id": "mode",
        "name": "Mode",
        "category": "mode",
        "type": "select",
        "currentValue": value,
        "options": available,
    }


def config_options() -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    if not os.environ.get("FAKE_ACP_NO_MODEL"):
        options.append(
            {
                "id": "model",
                "name": "Model",
                "category": "model",
                "type": "select",
                "currentValue": MODEL_VALUES[0][0],
                "options": [{"value": value, "name": name} for value, name in MODEL_VALUES],
            }
        )
    if os.environ.get("FAKE_ACP_MODE_OPTION"):
        values = os.environ.get("FAKE_ACP_MODE_VALUES")
        mode_ids = (
            [part.strip() for part in values.split(",") if part.strip()]
            if values is not None
            else ["build", "plan"]
        )
        current = os.environ.get("FAKE_ACP_CURRENT_MODE", mode_ids[0] if mode_ids else "build")
        options.append(
            {
                "id": "mode",
                "name": "Session Mode",
                "category": "mode",
                "type": "select",
                "currentValue": current,
                "options": [
                    {
                        "value": value,
                        "name": {
                            "build": "Build",
                            "plan": "Plan",
                            "read-only": "Read-only",
                        }.get(value, value),
                    }
                    for value in mode_ids
                ],
            }
        )
    # OpenCode style (effort only after a model is set) has no effort option up front.
    if not os.environ.get("FAKE_ACP_NO_EFFORT") and not os.environ.get("FAKE_ACP_EFFORT_ON_MODEL"):
        options.append(
            {
                "id": "thought_level",
                "name": "Thought level",
                "category": "thought_level",
                "type": "select",
                "currentValue": "medium",
                "options": [{"value": value, "name": name} for value, name in EFFORT_VALUES],
            }
        )
    return options


def handle_initialize(message: dict[str, Any]) -> None:
    auth_methods = (
        [{"id": "fake-login", "name": "Fake login"}] if os.environ.get("FAKE_ACP_AUTH") else []
    )
    caps: dict[str, Any] = {
        "loadSession": bool(os.environ.get("FAKE_ACP_LOAD")),
        "promptCapabilities": {
            "image": bool(os.environ.get("FAKE_ACP_IMAGE")),
            "audio": False,
            "embeddedContext": False,
        },
        "mcpCapabilities": {
            "http": bool(os.environ.get("FAKE_ACP_MCP_HTTP")),
            "sse": False,
        },
        "sessionCapabilities": {},
        "auth": {},
    }
    if os.environ.get("FAKE_ACP_RESUME"):
        caps["sessionCapabilities"] = {"resume": {}}
    if os.environ.get("FAKE_ACP_FORK"):
        caps["sessionCapabilities"] = {**caps["sessionCapabilities"], "fork": {}}
    if os.environ.get("FAKE_ACP_SYSPROMPT"):
        caps["sessionCapabilities"] = {
            **caps["sessionCapabilities"],
            "systemPrompt": {"mode": {"override": {}}},
        }
    respond(
        message["id"],
        {
            "protocolVersion": 1,
            "agentCapabilities": caps,
            "authMethods": auth_methods,
            "agentInfo": {"name": "fake-acp", "version": "0.0.1"},
        },
    )


MCP_SERVERS: list[dict[str, Any]] = []


def handle_new(message: dict[str, Any]) -> None:
    if os.environ.get("FAKE_ACP_AUTH"):
        error(message["id"], -32000, "authentication required")
        return
    MCP_SERVERS.clear()
    MCP_SERVERS.extend(
        server
        for server in (message.get("params") or {}).get("mcpServers") or ()
        if isinstance(server, dict)
    )
    respond(
        message["id"],
        {
            "sessionId": SESSION_ID,
            "modes": response_modes(),
            "configOptions": config_options(),
        },
    )
    if os.environ.get("FAKE_ACP_COMMANDS"):
        # The agent's own slash commands, right after the session opens: a plain one
        # with a hint, one without, a skill name that is not a command and a chassis UI command.
        update(
            {
                "sessionUpdate": "available_commands_update",
                "availableCommands": [
                    {
                        "name": "review",
                        "description": "Review the changes",
                        "input": {"hint": "<path>"},
                    },
                    {"name": "compact", "description": "Compact the conversation"},
                    {"name": "$imagegen", "description": "A skill, not a command"},
                    {"name": "model", "description": "Chassis drives this one"},
                ],
            }
        )


def handle_load(message: dict[str, Any]) -> None:
    # session/load replays the earlier conversation as updates *before* the response.
    text_update("replayed one")
    text_update("replayed two")
    respond(
        message["id"],
        {"modes": response_modes(), "configOptions": config_options()},
    )


def handle_set_config(message: dict[str, Any]) -> None:
    global EFFORT_ADDED
    params = message.get("params") or {}
    refused = os.environ.get("FAKE_ACP_REFUSE_MODE_IDS", "").split(",")
    if params.get("configId") == "mode" and (
        os.environ.get("FAKE_ACP_REFUSE_MODE") or params.get("value") in refused
    ):
        error(message["id"], -32603, "mode change refused")
        return
    options = config_options()
    for option in options:
        if option["id"] == params.get("configId"):
            option["currentValue"] = params.get("value")
    if os.environ.get("FAKE_ACP_EFFORT_ON_MODEL") and params.get("configId") == "model":
        # OpenCode advertises the effort option only after a model that supports it is set.
        EFFORT_ADDED = True
    if EFFORT_ADDED:
        options.append(
            {
                "id": "effort",
                "name": "Effort",
                "category": "thought_level",
                "type": "select",
                "currentValue": "default",
                "options": [
                    {"value": "low", "name": "Low"},
                    {"value": "medium", "name": "Medium"},
                    {"value": "high", "name": "High"},
                    {"value": "default", "name": "Default"},
                ],
            }
        )
    respond(message["id"], {"configOptions": options})
    if (
        params.get("configId") == "model"
        and os.environ.get("FAKE_ACP_FALLBACK_ON_MODEL") is not None
    ):
        # The model switch makes the agent leave the reviewer mode by itself.
        update(
            {
                "sessionUpdate": "current_mode_update",
                "currentModeId": os.environ["FAKE_ACP_FALLBACK_ON_MODEL"],
            }
        )


CODEX_OPTIONS = [
    {"optionId": "opt-allow", "name": "Allow once", "kind": "allow_once"},
    {"optionId": "opt-reject", "name": "Reject", "kind": "reject_once"},
]


def request_permission(tool_call: dict[str, Any]) -> dict[str, Any]:
    answer = call_client(
        "session/request_permission",
        {"sessionId": SESSION_ID, "toolCall": tool_call, "options": CODEX_OPTIONS},
    )
    return (answer.get("result") or {}).get("outcome") or {}


def codex_call(tool_id: str, status: str) -> None:
    update({"sessionUpdate": "tool_call_update", "toolCallId": tool_id, "status": status})


def codex_round(call: dict[str, Any], permission_call: dict[str, Any]) -> dict[str, Any]:
    """Announce a tool call, ask its permission the way Codex does, then finish the call."""
    update({"sessionUpdate": "tool_call", **call})
    outcome = request_permission(permission_call)
    selected = outcome.get("outcome") == "selected"
    codex_call(call["toolCallId"], "completed" if selected else "failed")
    return outcome


def handle_codex_prompt(text: str, request_id: Any) -> None:
    """The Codex permission sequences seen with codex-acp 2.3.0, and their variants."""
    kind = text.split(":", 1)[0]
    target = text.split(":", 1)[1].strip() if ":" in text else ""
    diff = {
        "type": "diff",
        "path": target,
        "oldText": "def add(a, b):\n    return a - b\n",
        "newText": "def add(a, b):\n    return a + b\n",
    }
    if kind in ("codex-mcp", "codex-after-complete"):
        call = {
            "toolCallId": "exec-5162",
            "kind": "execute",
            "title": "mcp.chassis.list_sessions",
            "status": "in_progress",
            "rawInput": {"server": "chassis", "tool": "list_sessions", "arguments": {}},
            "_meta": {"is_mcp_tool_call": True},
        }
        request_call = {"toolCallId": "exec-5162", "kind": "execute", "status": "pending"}
        outcome = codex_round(call, request_call)
        if kind == "codex-after-complete":
            # The same id again after the call finished: the announced fields must be gone.
            request_permission(request_call)
        text_update(f"codex answer {outcome.get('optionId') or outcome.get('outcome')}")
    elif kind == "codex-mcp-alt":
        call = {
            "toolCallId": "exec-5163",
            "kind": "execute",
            "title": "mcp.altro.list_issues",
            "status": "in_progress",
            "rawInput": {
                "server": "altro",
                "tool": "list_issues",
                "arguments": {"owner": "acme", "state": "open"},
            },
            "_meta": {"is_mcp_tool_call": True},
        }
        codex_round(call, {"toolCallId": "exec-5163", "kind": "execute", "status": "pending"})
        text_update("codex mcp alt")
    elif kind == "codex-mcp-unknown":
        call = {
            "toolCallId": "exec-5164",
            "kind": "execute",
            "title": "mcp.chassis.not_a_tool",
            "status": "in_progress",
            "rawInput": {"server": "chassis", "tool": "not_a_tool", "arguments": {}},
            "_meta": {"is_mcp_tool_call": True},
        }
        codex_round(call, {"toolCallId": "exec-5164", "kind": "execute", "status": "pending"})
        text_update("codex mcp unknown")
    elif kind == "codex-shell":
        call = {
            "toolCallId": "exec-5165",
            "kind": "execute",
            "title": "mcp.chassis.list_sessions",
            "status": "in_progress",
            "rawInput": {"command": "echo mcp.chassis.list_sessions"},
        }
        codex_round(call, {"toolCallId": "exec-5165", "kind": "execute", "status": "pending"})
        text_update("codex shell")
    elif kind == "codex-edit":
        call = {
            "toolCallId": "exec-7672",
            "kind": "edit",
            "title": "Editing files",
            "status": "in_progress",
            "content": [diff],
        }
        request_call = {
            "toolCallId": "exec-7672",
            "title": "Edit files",
            "kind": "edit",
            "status": "pending",
            "locations": [{"path": target}],
        }
        codex_round(call, request_call)
        text_update("codex edit")
    elif kind == "codex-memory-edit":
        call = {
            "toolCallId": "exec-7673",
            "kind": "edit",
            "title": "Editing files",
            "status": "in_progress",
            "content": [diff],
        }
        request_call = {
            "toolCallId": "exec-7673",
            "title": "Edit files",
            "kind": "edit",
            "status": "pending",
        }
        codex_round(call, request_call)
        text_update("codex memory edit")
    elif kind == "codex-update":
        call = {
            "toolCallId": "exec-5167",
            "kind": "edit",
            "title": "Editing files",
            "status": "in_progress",
        }
        update({"sessionUpdate": "tool_call", **call})
        update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "exec-5167",
                "status": "in_progress",
                "content": [diff],
            }
        )
        outcome = request_permission(
            {"toolCallId": "exec-5167", "kind": "edit", "status": "pending"}
        )
        codex_call(
            "exec-5167",
            "completed" if outcome.get("outcome") == "selected" else "failed",
        )
        text_update("codex update")
    elif kind == "codex-rawinput":
        call = {
            "toolCallId": "exec-5166",
            "kind": "execute",
            "title": "Command",
            "status": "in_progress",
            "rawInput": {"command": "echo announced"},
        }
        request_call = {
            "toolCallId": "exec-5166",
            "kind": "execute",
            "status": "pending",
            "title": "Command requested",
            "rawInput": {"command": "echo request"},
        }
        codex_round(call, request_call)
        text_update("codex rawinput")
    elif kind == "codex-unannounced":
        request_call = {
            "toolCallId": "exec-9999",
            "title": "Edit files",
            "kind": "edit",
            "status": "pending",
            "locations": [{"path": target}],
            "rawInput": {"filePath": target},
        }
        outcome = request_permission(request_call)
        codex_call(
            "exec-9999",
            "completed" if outcome.get("outcome") == "selected" else "failed",
        )
        text_update("codex unannounced")
    elif kind == "codex-memory-second":
        first, _, second = target.partition("|")
        first = first.strip()
        second = second.strip()
        call = {
            "toolCallId": "exec-7674",
            "kind": "edit",
            "title": "Editing files",
            "status": "in_progress",
            "content": [
                {**diff, "path": first},
                {**diff, "path": second},
            ],
        }
        request_call = {
            "toolCallId": "exec-7674",
            "title": "Edit files",
            "kind": "edit",
            "status": "pending",
            "locations": [{"path": first}, {"path": second}],
        }
        codex_round(call, request_call)
        text_update("codex memory second")
    elif kind == "codex-open-call":
        update(
            {
                "sessionUpdate": "tool_call",
                "toolCallId": "exec-7000",
                "kind": "edit",
                "title": "Editing files",
                "status": "in_progress",
                "content": [diff],
            }
        )
        text_update("codex open call")
    respond(request_id, {"stopReason": "end_turn"})


def handle_prompt(message: dict[str, Any]) -> None:
    params = message.get("params") or {}
    blocks = params.get("prompt") or []
    text = ""
    if blocks and isinstance(blocks[-1], dict):
        text = blocks[-1].get("text") or ""  # the user's text is last, after chassis blocks
    # A prepared prompt (the orchestrator instructions) comes first: the behaviour keyword may be
    # in a later block.
    for block in blocks:
        if isinstance(block, dict) and str(block.get("text", "")).startswith(
            ("mcp:", "write:", "stop:", "error:", "slow-cancel")
        ):
            text = block["text"]
            break
    request_id = message["id"]

    if text.startswith("error:"):
        # An error answer to the prompt (a usage limit, say); the process stays alive.
        error(request_id, -32603, text.split(":", 1)[1])
        return
    if text.startswith("stop:"):
        # ``stop:max_tokens`` and friends: answer with exactly that stop reason.
        respond(request_id, {"stopReason": text.split(":", 1)[1]})
        return
    if text == "ratelimit":
        update(
            {
                "sessionUpdate": "usage_update",
                "used": 10,
                "size": 100,
                "cost": {"amount": 0.25, "currency": "USD"},
                "_meta": {
                    "_claude/rateLimit": {
                        "status": "allowed",
                        "rateLimitType": "five_hour",
                        "utilization": 0.42,
                        "resetsAt": 1900000000,
                    }
                },
            }
        )
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "cancel":
        text_update("working")
        PENDING[request_id] = {"ignore": False}
        return
    if text == "slow-cancel":
        text_update("working")
        PENDING[request_id] = {"ignore": True}
        return
    if text.startswith("mcp:"):
        # ``mcp:<tool>``: call a chassis tool over the HTTP MCP server from session/new.
        name = text.split(":", 1)[1].strip()
        result = call_http_tool(name, os.environ.get("FAKE_ACP_TOOL_ARG") or "")
        text_update(f"mcp result {result}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text.startswith("write:"):
        # ``write:<absolute path>``: an edit permission request the chassis guard may refuse.
        target = text.split(":", 1)[1].strip()
        call = {
            "toolCallId": "call-write",
            "title": f"Edit {target}",
            "name": "edit",
            "kind": "edit",
            "status": "pending",
            "locations": [{"path": target}],
            "rawInput": {"filePath": target},
        }
        update({"sessionUpdate": "tool_call", **call})
        answer = call_client(
            "session/request_permission",
            {
                "sessionId": SESSION_ID,
                "toolCall": call,
                "options": [
                    {"optionId": "opt-allow", "name": "Allow once", "kind": "allow_once"},
                    {"optionId": "opt-reject", "name": "Reject", "kind": "reject_once"},
                ],
            },
        )
        outcome = (answer.get("result") or {}).get("outcome") or {}
        update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "call-write",
                "status": "completed" if outcome.get("outcome") == "selected" else "failed",
            }
        )
        text_update(f"write answer {outcome.get('optionId') or outcome.get('outcome')}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text.startswith("codex-"):
        handle_codex_prompt(text, request_id)
        return
    if text in ("permission", "permission-once"):
        options = [
            {"optionId": "opt-allow", "name": "Allow once", "kind": "allow_once"},
            {"optionId": "opt-reject", "name": "Reject", "kind": "reject_once"},
        ]
        if text == "permission":
            options.insert(
                1, {"optionId": "opt-always", "name": "Always allow", "kind": "allow_always"}
            )
        update(
            {
                "sessionUpdate": "tool_call",
                "toolCallId": "call-perm",
                "title": "Run pytest",
                "name": "bash",
                "kind": "execute",
                "status": "pending",
                "rawInput": {"command": "pytest -q"},
            }
        )
        answer = call_client(
            "session/request_permission",
            {
                "sessionId": SESSION_ID,
                "toolCall": {
                    "toolCallId": "call-perm",
                    "title": "Run pytest",
                    "name": "bash",
                    "kind": "execute",
                    "status": "pending",
                    "rawInput": {"command": "pytest -q"},
                },
                "options": options,
            },
        )
        outcome = (answer.get("result") or {}).get("outcome") or {}
        update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "call-perm",
                "status": "completed",
                "content": [
                    {
                        "type": "content",
                        "content": {
                            "type": "text",
                            "text": f"outcome={json.dumps(outcome, sort_keys=True)}",
                        },
                    }
                ],
            }
        )
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "fs":
        fs = call_client("fs/read_text_file", {"sessionId": SESSION_ID, "path": "/tmp/fake.txt"})
        terminal = call_client(
            "terminal/create",
            {"sessionId": SESSION_ID, "command": "ls", "args": []},
        )
        elicitation = call_client(
            "elicitation/create",
            {"sessionId": SESSION_ID, "message": "Pick one", "mode": "form"},
        )
        fs_code = (fs.get("error") or {}).get("code")
        terminal_code = (terminal.get("error") or {}).get("code")
        action = (elicitation.get("result") or {}).get("action")
        text_update(f"fs={fs_code} terminal={terminal_code} elicitation={action}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "env":
        text_update(f"key={os.environ.get('FAKE_ACP_KEY', '')}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "endpoint-env":
        text_update(
            f"endpoint={os.environ.get('ANTHROPIC_BASE_URL', '')} "
            f"model={os.environ.get('ANTHROPIC_MODEL', '')} "
            f"config={os.environ.get('CLAUDE_CONFIG_DIR', '')}"
        )
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "config-env":
        text_update(f"policy={os.environ.get('OPENCODE_CONFIG_CONTENT', '')}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text.startswith("mode-update:"):
        mode_id = text.split(":", 1)[1].strip()
        update({"sessionUpdate": "current_mode_update", "currentModeId": mode_id})
        text_update(f"mode update {mode_id}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text.startswith("model-change:"):
        mode_id = text.split(":", 1)[1].strip()
        update(
            {
                "sessionUpdate": "notice",
                "severity": "warning",
                "title": "model does not support auto",
                "description": f"falling back to {mode_id}",
            }
        )
        update({"sessionUpdate": "current_mode_update", "currentModeId": mode_id})
        text_update(f"model fallback {mode_id}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text.startswith("config-mode:"):
        value = text.split(":", 1)[1].strip()
        options = config_options()
        options = [
            item for item in options if item.get("id") != "mode" and item.get("category") != "mode"
        ]
        values = [
            part.strip()
            for part in os.environ.get("FAKE_ACP_MODES", "default,acceptEdits,auto").split(",")
            if part.strip()
        ]
        options.append(
            {
                "id": "mode",
                "name": "Mode",
                "category": "mode",
                "type": "select",
                "currentValue": value,
                "options": [{"value": item, "name": item} for item in values],
            }
        )
        update({"sessionUpdate": "config_option_update", "configOptions": options})
        text_update(f"config mode {value}")
        respond(request_id, {"stopReason": "end_turn"})
        return
    if text == "explode":
        text_update("about to fail")
        sys.stderr.write(f"exploded with key {os.environ.get('FAKE_ACP_KEY', '')}\n")
        sys.stderr.flush()
        os._exit(2)

    update(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "call-read",
            "title": "Read notes.md",
            "name": "read",
            "kind": "read",
            "status": "in_progress",
            "locations": [{"path": "/w/notes.md"}],
            "rawInput": {"path": "/w/notes.md"},
        }
    )
    text_update("hello from the fake agent")
    update(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "call-read",
            "status": "completed",
            "content": [{"type": "content", "content": {"type": "text", "text": "note body"}}],
        }
    )
    update(
        {
            "sessionUpdate": "plan",
            "entries": [
                {"content": "First step", "priority": "high", "status": "completed"},
                {"content": "Second step", "priority": "medium", "status": "in_progress"},
            ],
        }
    )
    update(
        {
            "sessionUpdate": "usage_update",
            "used": 1200,
            "size": 200000,
            "cost": {"amount": 0.0123, "currency": "USD"},
        }
    )
    update(
        {
            "sessionUpdate": "notice",
            "severity": "info",
            "title": "fake notice",
            "description": "notices are live, not history",
        }
    )
    respond(request_id, {"stopReason": "end_turn"})


def call_http_tool(name: str, argument: str) -> str:
    """One MCP tools/call over streamable HTTP, enough for the fake agent's tests."""
    import urllib.request

    server = next((item for item in MCP_SERVERS if item.get("type") == "http"), None)
    if server is None:
        return "no http mcp server"
    url = str(server.get("url") or "")
    headers = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
    for header in server.get("headers") or ():
        if isinstance(header, dict) and header.get("name") and header.get("value"):
            headers[str(header["name"])] = str(header["value"])
    arguments: dict[str, Any] = {}
    if name == "mem_read":
        arguments = {"path": argument or "project.md"}
    elif name == "mem_append":
        arguments = {
            "path": argument.split("|")[0],
            "line": argument.split("|")[1],
            "version": argument.split("|")[2],
        }
    elif name == "todo_list":
        arguments = {}

    def post(payload: dict[str, Any], session_id: str | None) -> tuple[str, str | None]:
        body = json.dumps(payload).encode()
        request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
        if session_id:
            request.add_header("mcp-session-id", session_id)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.read().decode("utf-8", "replace"), response.headers.get(
                    "mcp-session-id"
                )
        except Exception as exc:  # noqa: BLE001 - the fake agent reports what it got
            return f"error {exc}", None

    def parse(raw: str, want: int) -> dict[str, Any]:
        candidates: list[dict[str, Any]] = []
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    candidates.append(json.loads(line[5:].strip()))
                except ValueError:
                    continue
        if not candidates:
            try:
                candidates = [json.loads(raw)]
            except ValueError:
                return {}
        for item in candidates:
            if isinstance(item, dict) and item.get("id") == want:
                return item
        return candidates[-1] if candidates else {}

    _, session_id = post(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2026-01-01",
                "capabilities": {},
                "clientInfo": {"name": "fake-acp", "version": "0.0.1"},
            },
        },
        None,
    )
    post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
    raw, _ = post(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        session_id,
    )
    payload = parse(raw, 2)
    result = payload.get("result") or {}
    content = result.get("content") or []
    if content and isinstance(content[0], dict):
        return str(content[0].get("text") or "")[:500]
    return json.dumps(payload)[:500]


def handle_cancel(message: dict[str, Any]) -> None:
    record({"cancel": message.get("params")})
    for request_id, pending in list(PENDING.items()):
        if pending.get("ignore"):
            continue
        respond(request_id, {"stopReason": "cancelled"})
        PENDING.pop(request_id, None)


def handle(message: dict[str, Any]) -> None:
    method = message.get("method")
    if method is None:
        return
    record({"recv": message})
    if method == "initialize":
        handle_initialize(message)
    elif method == "session/new":
        handle_new(message)
    elif method == "session/load":
        handle_load(message)
    elif method == "session/resume":
        respond(message["id"], {"modes": response_modes(), "configOptions": config_options()})
    elif method == "session/fork":
        respond(
            message["id"],
            {
                "sessionId": "fake-forked-session",
                "modes": response_modes(),
                "configOptions": config_options(),
            },
        )
    elif method == "session/set_mode":
        refused = os.environ.get("FAKE_ACP_REFUSE_MODE_IDS", "").split(",")
        params = message.get("params") or {}
        if os.environ.get("FAKE_ACP_REFUSE_MODE") or params.get("modeId") in refused:
            error(message["id"], -32603, "mode change refused")
        else:
            fallback = os.environ.get("FAKE_ACP_AUTO_FALLBACK")
            if fallback and params.get("modeId") == "auto":
                update({"sessionUpdate": "current_mode_update", "currentModeId": fallback})
                options = [
                    item
                    for item in config_options()
                    if item.get("id") != "mode" and item.get("category") != "mode"
                ]
                options.append(mode_config_option(fallback))
                update({"sessionUpdate": "config_option_update", "configOptions": options})
            respond(message["id"])
    elif method == "session/set_config_option":
        handle_set_config(message)
    elif method == "session/prompt":
        handle_prompt(message)
    elif method == "session/cancel":
        handle_cancel(message)
    elif method == "session/close":
        respond(message["id"])
    elif "id" in message:
        error(message["id"], -32601, f"unsupported method {method}")


def main() -> int:
    for raw in sys.stdin:
        if not raw.strip():
            continue
        try:
            message = json.loads(raw)
        except ValueError:
            continue
        if isinstance(message, dict):
            handle(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
