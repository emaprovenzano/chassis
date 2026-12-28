#!/usr/bin/env python3
"""Refresh the packaged harness table from the official registry.

Run by hand, never at runtime::

    uv run python scripts/acp_registry.py            # refresh from main
    uv run python scripts/acp_registry.py --check    # print what would change

The registry (``agentclientprotocol/registry``, Apache-2.0) stores one ``agent.json`` per agent
with the distribution for every platform. This script keeps only the agents chassis lists, picks
the Linux package/executable, and writes ``src/chassis/harnesses.toml``. What the registry does
not know (``verified``, the profile, ``requires``, the config variable, the sign-in and resume
commands, the licence) is preserved from the existing file, and the rows only chassis knows
(``antigravity``, ``custom-acp``) are kept.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REGISTRY = "https://raw.githubusercontent.com/agentclientprotocol/registry/main"
API = "https://api.github.com/repos/agentclientprotocol/registry/commits/main"
#: Registry ids that chassis names after the CLI.
HARNESS_IDS = {"claude-acp": "claude-code", "codex-acp": "codex"}
AGENTS = (
    "opencode",
    "claude-acp",
    "codex-acp",
    "gemini",
    "goose",
    "qwen-code",
    "github-copilot",
    "kimi",
    "cursor",
    "junie",
)
#: Rows only chassis knows: the registry has no entry, so they come back unchanged, in this order.
CHASSIS_ONLY = ("antigravity", "custom-acp")
TARGET = Path(__file__).resolve().parents[1] / "src" / "chassis" / "harnesses.toml"
TIMEOUT_S = 20


def fetch_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "chassis-acp-registry"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.loads(response.read().decode("utf-8"))


def registry_commit() -> str:
    try:
        data = fetch_json(API)
    except (urllib.error.URLError, ValueError, TimeoutError):
        return "main"
    sha = data.get("sha") if isinstance(data, dict) else None
    return sha if isinstance(sha, str) and sha else "main"


def linux_target() -> str:
    machine = platform.machine().lower()
    return "linux-aarch64" if machine in {"aarch64", "arm64"} else "linux-x86_64"


def npm_bin(package: str) -> str | None:
    """The one bin *package* installs (``npm view``), or ``None`` when unknown or ambiguous."""
    try:
        done = subprocess.run(
            ["npm", "view", package, "bin", "--json"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
        bins = json.loads(done.stdout or "null")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if isinstance(bins, dict) and len(bins) == 1:
        return str(next(iter(bins)))
    return None


def command_for(
    entry: dict[str, Any], prefer_npm: bool = False
) -> tuple[str, list[str], str, str] | None:
    """``(command, args, via, package)`` for this machine, or ``None`` when unsupported.

    An npm package becomes ``via = "npm"`` (chassis installs it once) when its bin is
    known; otherwise it stays ``npx``. *prefer_npm* (the row is already ``npm``) skips a binary
    distribution: chassis installs the package itself, a binary would have to be on PATH.
    """
    distribution = entry.get("distribution")
    if not isinstance(distribution, dict):
        return None
    binary = None if prefer_npm else distribution.get("binary")
    if isinstance(binary, dict) and isinstance(binary.get(linux_target()), dict):
        target = binary[linux_target()]
        cmd = target.get("cmd")
        args = target.get("args")
        if isinstance(cmd, str) and cmd:
            command = Path(cmd).name
            return command, [arg for arg in args or () if isinstance(arg, str)], "binary", ""
    npx = distribution.get("npx")
    if isinstance(npx, dict) and isinstance(npx.get("package"), str):
        package = npx["package"]
        extra = [arg for arg in npx.get("args") or () if isinstance(arg, str)]
        bin_name = npm_bin(package)
        if bin_name is not None:
            return bin_name, extra, "npm", package
        print(f"{package}: bin unknown, kept as npx", file=sys.stderr)
        return "npx", ["-y", package, *extra], "npx", ""
    uvx = distribution.get("uvx")
    if isinstance(uvx, dict) and isinstance(uvx.get("package"), str):
        args = [uvx["package"]]
        args.extend(arg for arg in uvx.get("args") or () if isinstance(arg, str))
        return "uvx", args, "uvx", ""
    return None


#: The fields of a row that only a person knows: the registry never overwrites them.
KEPT = (
    "license",
    "verified",
    "profile",
    "requires",
    "binary_env",
    "binary",
    "config_dir_env",
    "supports_endpoint",
    "login_hint",
    "usage",
    "resume_command",
    "project_config",
)


def existing_rows(path: Path) -> dict[str, dict[str, Any]]:
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    rows = document.get("harnesses")
    result: dict[str, dict[str, Any]] = {}
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                result[row["id"]] = row
    return result


def quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render(rows: list[dict[str, Any]], commit: str) -> str:
    lines = [
        "# chassis harness table.",
        "#",
        "# Generated by scripts/acp_registry.py from agentclientprotocol/registry at commit",
        f"# {commit}, Apache-2.0.",
        "# The registry is read only by hand, never at runtime.",
        "#",
        "# verified = true means chassis has run this harness for real "
        "(a real run, not only its listing);",
        "# everything else is listed unverified, with its docs link.",
        "# resume_command is a shell template: {id} is the session id, {cwd} the quoted working",
        "# directory. requires lists the commands that must be on PATH; the first is the program a",
        "# connection's `executable` replaces.",
        '# via = "npx" means the command only proves npx exists: the package is fetched on '
        "first run.",
        '# via = "npm" means chassis installs `package` (name@version, pinned) once into its data '
        "dir, at first",
        "# use, and runs its bin `command`; a new version installs next to the old one.",
    ]
    for row in rows:
        lines.extend(
            [
                "",
                "[[harnesses]]",
                f"id = {quote(row['id'])}",
                f"label = {quote(row['label'])}",
                f"command = {quote(row['command'])}",
                f"args = [{', '.join(quote(arg) for arg in row['args'])}]",
            ]
        )
        if row.get("package"):
            lines.append(f"package = {quote(row['package'])}")
        lines.extend(
            [
                f"docs = {quote(row.get('docs') or '')}",
                f"license = {quote(row.get('license') or '')}",
                f"verified = {'true' if row['verified'] else 'false'}",
                f"via = {quote(row['via'])}",
                f"profile = {quote(row['profile'])}",
            ]
        )
        if row.get("requires") is not None:
            lines.append(f"requires = [{', '.join(quote(item) for item in row['requires'])}]")
        if row.get("binary_env"):
            lines.append(f"binary_env = {quote(row['binary_env'])}")
            lines.append(f"binary = {quote(row['binary'])}")
        lines.extend(
            [
                f"config_dir_env = {quote(row['config_dir_env'])}",
                f"supports_endpoint = {'true' if row['supports_endpoint'] else 'false'}",
                f"login_hint = {quote(row['login_hint'])}",
            ]
        )
        if row.get("usage"):
            lines.append(f"usage = {quote(row['usage'])}")
        lines.append(f"resume_command = {quote(row['resume_command'])}")
        if row.get("project_config"):
            names = ", ".join(quote(name) for name in row["project_config"])
            lines.append(f"project_config = [{names}]")
    return "\n".join(lines) + "\n"


def build_rows(existing: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for agent_id in AGENTS:
        try:
            entry = fetch_json(f"{REGISTRY}/{agent_id}/agent.json")
        except (urllib.error.URLError, ValueError, TimeoutError) as exc:
            print(f"skip {agent_id}: {exc}", file=sys.stderr)
            continue
        harness_id = HARNESS_IDS.get(agent_id, agent_id)
        kept = existing.get(harness_id, {})
        resolved = command_for(entry, prefer_npm=kept.get("via") == "npm")
        if resolved is None:
            print(f"skip {agent_id}: no usable distribution", file=sys.stderr)
            continue
        command, args, via, package = resolved
        docs = entry.get("website") or entry.get("repository") or entry.get("license_url") or ""
        rows.append(
            {
                "id": harness_id,
                "label": kept.get("label") or entry.get("name") or agent_id,
                "command": command,
                "args": args,
                "package": package,
                "docs": docs,
                "license": kept.get("license") or entry.get("license") or "unknown",
                "verified": kept.get("verified") is True,
                "via": via,
                "profile": kept.get("profile", "generic"),
                "requires": kept.get("requires") or (["node", "npm"] if via == "npm" else None),
                "binary_env": kept.get("binary_env", ""),
                "binary": kept.get("binary", ""),
                "config_dir_env": kept.get("config_dir_env", ""),
                "supports_endpoint": kept.get("supports_endpoint") is True,
                "login_hint": kept.get("login_hint", ""),
                "usage": kept.get("usage", ""),
                "resume_command": kept.get("resume_command", ""),
                "project_config": kept.get("project_config"),
            }
        )
    for harness_id in CHASSIS_ONLY:
        row = existing.get(harness_id)
        if row is not None:
            rows.append(dict(row))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="print the table, write nothing")
    parser.add_argument("--commit", help="registry commit to record in the header")
    args = parser.parse_args(argv)

    rows = build_rows(existing_rows(TARGET))
    if not rows:
        print("no agents fetched; nothing written", file=sys.stderr)
        return 1
    text = render(rows, args.commit or registry_commit())
    if args.check:
        print(text)
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET} ({len(rows)} agents)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
