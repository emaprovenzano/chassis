"""What the harnesses last said about themselves, asked at most once an hour per connection.

The question runs in the probe child (which may resolve a key); this keeps its answer. A failed
probe is never kept, so the next read asks again.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..engines.probe import HarnessFacts

DEFAULT_TTL_S = 3600.0

#: One request for the probe child: its answer dict.
Runner = Callable[[dict[str, Any]], dict[str, Any]]


def _default_runner(request: dict[str, Any]) -> dict[str, Any]:
    from .probe import run_probe

    return run_probe("harness", request)


class FactsCache:
    def __init__(
        self,
        *,
        ttl_s: float = DEFAULT_TTL_S,
        clock: Callable[[], float] = time.monotonic,
        runner: Runner | None = None,
    ) -> None:
        self._ttl = ttl_s
        self._clock = clock
        self._runner = runner or _default_runner
        self._facts: dict[str, tuple[float, HarnessFacts]] = {}
        self._errors: dict[str, str] = {}

    def get(self, connection_id: str, request: dict[str, Any]) -> HarnessFacts | None:
        """The facts of a connection; ``None`` when its harness cannot be asked.

        The last failure's raw text stays available through :meth:`error`: a login error is shown
        to the person instead of the saved model list.
        """
        now = self._clock()
        kept = self._facts.get(connection_id)
        if kept is not None and kept[0] > now:
            return kept[1]
        answer = self._runner(request)
        if not answer.get("ok"):
            self._errors[connection_id] = str(answer.get("details") or answer.get("error") or "")
            return None
        self._errors.pop(connection_id, None)
        facts = HarnessFacts.from_dict(answer)
        self._facts[connection_id] = (now + self._ttl, facts)
        return facts

    def error(self, connection_id: str) -> str | None:
        """The raw text of the last failed probe of a connection, ``None`` when it answered."""
        return self._errors.get(connection_id)

    def forget(self, connection_id: str) -> None:
        """Ask the harness again on the next read (a check, a save)."""
        self._facts.pop(connection_id, None)
