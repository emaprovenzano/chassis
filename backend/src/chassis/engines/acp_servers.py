"""The ``mcpServers`` list an ACP agent is handed in ``session/new``."""

from __future__ import annotations

from typing import Any


def _mcp_servers(servers: dict[str, Any], *, http_ok: bool = False) -> list[dict[str, Any]]:
    """The ACP ``mcpServers`` list: stdio servers always, HTTP ones only when supported.

    The manager hands the chassis tools over as one HTTP entry (``headers`` as a mapping, the
    shape Claude Code takes too); other entries are plain stdio servers.
    """
    result: list[dict[str, Any]] = []
    for name, server in servers.items():
        if not isinstance(server, dict):
            continue
        kind = server.get("type") or "stdio"
        if kind == "http":
            if not http_ok:
                continue
            url = server.get("url")
            if not isinstance(url, str) or not url:
                continue
            headers_in = server.get("headers")
            headers = [
                {"name": key, "value": value}
                for key, value in (headers_in.items() if isinstance(headers_in, dict) else ())
                if isinstance(key, str) and isinstance(value, str)
            ]
            result.append({"type": "http", "name": name, "url": url, "headers": headers})
            continue
        if kind != "stdio":
            continue
        command = server.get("command")
        if not isinstance(command, str) or not command:
            continue
        args = [arg for arg in server.get("args") or () if isinstance(arg, str)]
        raw_env = server.get("env")
        env = raw_env if isinstance(raw_env, dict) else {}
        result.append(
            {
                "name": name,
                "command": command,
                "args": args,
                "env": [
                    {"name": key, "value": value}
                    for key, value in env.items()
                    if isinstance(value, str)
                ],
            }
        )
    return result
