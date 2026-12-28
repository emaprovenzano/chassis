"""``python -m chassis``: the same entry point as the installed ``chassis`` script.

Always with ``-P``: without it Python imports a ``chassis`` folder of the current one first.

Claude Code runs ``<python> -P -m chassis key-helper <connection id>`` as its ``apiKeyHelper``
Going through the module keeps the helper on the same interpreter, the same environment
and the same ``connections.toml`` as the server, without depending on the shell's PATH.
"""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
