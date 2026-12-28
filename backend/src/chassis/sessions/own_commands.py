"""The chassis memory commands in an agent's shell: they need no card.

The agent asks for every command and chassis reads it here: only one ``chassis mem|todo <action>``,
with nothing the shell would expand, chain or redirect. A quoted here-document may carry the text
read from stdin. What the session may write is decided by the server, from the session's token.
"""

from __future__ import annotations

import re
import shlex
from typing import Any

from ..acp import fields
from ..tools.registry import cli_commands

#: What the shell acts on outside quotes, and what it still expands inside double quotes.
_UNQUOTED = frozenset(";&|$`<>(){}*?[~\\\n\r")
_DOUBLE_QUOTED = frozenset("$`\\")
#: ``command <<'EOF'`` + text + ``EOF``: quoted, so nothing in the text is expanded.
_HEREDOC = re.compile(r"([^\n]*?)<<[ \t]*'([A-Za-z_][A-Za-z0-9_]*)'[ \t]*\n(.*)", re.DOTALL)
_COMMANDS = frozenset(tuple(command.split()) for command in cli_commands(None))


def is_memory_command(tool_input: dict[str, Any] | None) -> bool:
    """Whether this input runs exactly one chassis memory or todo command."""
    command = fields.command_of(tool_input)
    if command is None:
        return False
    if isinstance(command, list):
        return tuple(command[:3]) in _COMMANDS
    words = _words(_without_heredoc(command.strip()))
    return words is not None and tuple(words[:3]) in _COMMANDS


def _without_heredoc(command: str) -> str:
    """The command line without its quoted here-document, when the text ends the command."""
    found = _HEREDOC.fullmatch(command)
    if found is None:
        return command
    head, mark, body = found.groups()
    lines = body.split("\n")
    # The shell stops at the first closing line: anything after it would be another command.
    return head if mark in lines and lines.index(mark) == len(lines) - 1 else command


def _words(line: str) -> list[str] | None:
    """The words of a plain command line; ``None`` when the shell would do more than run it."""
    quote = ""
    for char in line:
        if quote:
            if char == quote:
                quote = ""
            elif quote == '"' and char in _DOUBLE_QUOTED:
                return None
        elif char in "'\"":
            quote = char
        elif char in _UNQUOTED:
            return None
    try:
        return shlex.split(line)
    except ValueError:
        return None
