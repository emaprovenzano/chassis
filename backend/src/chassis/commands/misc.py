"""Small commands: the key helper for Claude Code and the desktop launcher."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ..launchers import desktop_install, desktop_uninstall
from . import common, output

if TYPE_CHECKING:
    pass


def key_helper(connection_id: str) -> int:
    """Print one connection's key to stdout, and nothing else.

    This is what Claude Code runs for ``apiKeyHelper``: the value must be the only thing on stdout,
    an error goes to stderr, and nothing is ever logged.
    """
    from ..connections.catalog import ConnectionCatalog
    from ..connections.connection import ConnectionUnavailable, UnknownConnection

    catalog = ConnectionCatalog()
    try:
        value = catalog.secret_value(connection_id)
    except UnknownConnection:
        print(f"chassis key-helper: unknown connection {connection_id!r}", file=sys.stderr)
        return common.EXIT_ERROR
    except ConnectionUnavailable as exc:
        print(f"chassis key-helper: {exc}", file=sys.stderr)
        return common.EXIT_ERROR
    sys.stdout.write(value + "\n")
    sys.stdout.flush()
    return common.EXIT_OK


def _running_chassis() -> str | None:
    if not sys.argv:
        return None
    try:
        path = Path(sys.argv[0]).expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    if path.is_file() and path.name.lower() in ("chassis", "chassis.exe"):
        return str(path)
    return None


def _desktop_install() -> int:
    try:
        lines = desktop_install(_running_chassis())
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        output.emit([("error", "desktop", str(exc))])
        return common.EXIT_ERROR
    output.emit([("ok", "desktop", line) for line in lines])
    return common.EXIT_OK


def _desktop_uninstall() -> int:
    try:
        lines = desktop_uninstall()
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        output.emit([("error", "desktop", str(exc))])
        return common.EXIT_ERROR
    output.emit([("ok", "desktop", line) for line in lines])
    return common.EXIT_OK


def desktop(args: argparse.Namespace) -> int:
    return _desktop_uninstall() if args.action == "uninstall" else _desktop_install()
