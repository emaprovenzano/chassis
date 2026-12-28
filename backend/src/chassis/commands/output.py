"""Command output: short lines with a status word first, colour only on a TTY.

Every line is ``<status> <label> <text>``: the status word is a fixed vocabulary so the output
can be skimmed and grepped (``ok``, ``running``, ``stopped``, ``warn``, ``error``). Colour is
added only when the stream is a terminal and ``NO_COLOR`` is unset; ``--json`` commands print
JSON instead and never use this module's colours.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from typing import Any, TextIO

STATUS_WIDTH = 7
COLOURS = {
    "ok": "32",
    "running": "32",
    "stopped": "2",
    "warn": "33",
    "error": "31",
}
JSON_INDENT = 2


def _stream(stream: TextIO | None) -> TextIO:
    return sys.stdout if stream is None else stream


def is_tty(stream: TextIO | None = None) -> bool:
    """Whether *stream* (stdout by default) is a terminal: progress lines and colour need one."""
    try:
        return bool(_stream(stream).isatty())
    except (AttributeError, ValueError):
        return False


def colour_enabled(stream: TextIO | None = None) -> bool:
    """Whether ANSI colour belongs in *stream*: a TTY, no ``NO_COLOR``, not a dumb terminal."""
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return is_tty(stream)


class Progress:
    """One line on stderr saying what a slow check is doing, on a terminal only.

    ``step("checking Claude Code…")`` draws it; ``clear()`` erases it just before the row it was
    about is printed, so the line never stays behind. Off a terminal both are no-ops: a piped or
    captured run keeps exactly the output it had.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream if stream is not None else sys.stderr
        self._shown = False

    def step(self, text: str) -> None:
        """Show *text* on the line, replacing what was there."""
        if not is_tty(self._stream):
            return
        self._stream.write(f"\r\x1b[K{text}")
        self._stream.flush()
        self._shown = True

    def clear(self) -> None:
        """Erase the line, so the next row printed takes its place."""
        if not self._shown:
            return
        self._stream.write("\r\x1b[K")
        self._stream.flush()
        self._shown = False


def _paint(word: str, status: str, colour: bool) -> str:
    code = COLOURS.get(status)
    return f"\x1b[{code}m{word}\x1b[0m" if colour and code else word


def line(status: str, label: str, text: str = "", *, label_width: int = 0) -> str:
    """One output line for the terminal, without trailing spaces (colour as for stdout)."""
    word = _paint(status.ljust(STATUS_WIDTH), status, colour_enabled())
    return f"{word} {label.ljust(label_width)}  {text}".rstrip()


def block(
    label: str, lines: Sequence[str], *, bare: str | None = None, after: Sequence[str] = ()
) -> str:
    """The text of one ``emit`` row that spans lines: *lines* under the first one's text, then
    *bare* (a command or an address) alone at the left edge so it can be copied whole, then *after*
    under the text again."""
    pad = " " * (STATUS_WIDTH + 1 + len(label) + 2)
    text = ("\n" + pad).join(lines)
    if bare is not None:
        text += "\n\n" + bare
    if after:
        text += "\n\n" + pad + ("\n" + pad).join(after)
    return text


def emit(
    rows: Sequence[tuple[str, str, str]],
    *,
    stream: TextIO | None = None,
    label_width: int | None = None,
) -> None:
    """Print ``(status, label, text)`` rows, labels padded to one width.

    *label_width* keeps one width when the rows are printed a few at a time; by default it is
    that of the longest label of this call.

    Error lines go to stderr, everything else to stdout: ``chassis mem push > /dev/null`` still
    shows what failed, and the exit code stays the machine-readable answer.
    """
    width = (
        label_width
        if label_width is not None
        else max((len(label) for _, label, _ in rows), default=0)
    )
    for status, label, text in rows:
        target = sys.stderr if stream is None and status == "error" else _stream(stream)
        word = _paint(status.ljust(STATUS_WIDTH), status, colour_enabled(target))
        # Piped, stdout is buffered and stderr is not: flush so the lines keep their order.
        sys.stdout.flush()
        print(f"{word} {label.ljust(width)}  {text}".rstrip(), file=target)
        target.flush()


def table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    stream: TextIO | None = None,
) -> None:
    """Plain column table (no colour): used for the sessions list."""
    target = _stream(stream)
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    head = "  ".join(header.ljust(widths[i]) for i, header in enumerate(headers))
    print(head.rstrip(), file=target)
    for row in rows:
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip(), file=target)


def emit_json(payload: Any, *, stream: TextIO | None = None) -> None:
    text = json.dumps(payload, indent=JSON_INDENT, ensure_ascii=False, default=str)
    print(text, file=_stream(stream))
