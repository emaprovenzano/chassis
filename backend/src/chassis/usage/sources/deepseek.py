"""The DeepSeek account balance: ``GET https://api.deepseek.com/user/balance``.

The request runs in the ``chassis provider-probe balance`` child: the key is resolved there and
never enters this process. Only the balance (a number) is cached, and kept in ``usage.json`` so the
last figure still shows, marked stale, when the API cannot be reached.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ...connections.connection import Connection
from ...connections.probe import run_probe
from ..store import UsageStore

BALANCE_TTL_S = 60.0
SOURCE = "deepseek-api"
CURRENCY = "USD"

#: connection id -> the balance in USD, or None; the default asks the probe child.
BalanceProbe = Callable[[str], float | None]


def probe_balance(connection_id: str) -> float | None:
    """Ask the probe child for one connection's balance; the key stays in that process."""
    result = run_probe("balance", {"connection": connection_id})
    if not result.get("ok"):
        return None
    value = result.get("balance_usd")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class DeepSeekBalanceSource:
    def __init__(
        self,
        store: UsageStore,
        *,
        probe: BalanceProbe | None = None,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
        ttl_s: float = BALANCE_TTL_S,
    ) -> None:
        self._store = store
        self._probe = probe or probe_balance
        self._clock = clock or time.monotonic
        self._now = now or (lambda: datetime.now(UTC))
        self._ttl = ttl_s
        self._checked: dict[str, float] = {}
        #: The connections read well in this process; every other saved figure is stale.
        self._fresh: set[str] = set()

    def entry(self, connection: Connection) -> dict[str, Any] | None:
        """The balance of one connection, or ``None`` when there is none to show.

        No figure and nothing known from before means no row at all: a connection without a key
        reference simply has no balance, and a number is the only thing ever shown or cached.
        """
        saved = self._store.get("balance", connection.id)
        if saved is None or not isinstance(saved.get("value"), (int, float)):
            return None
        row: dict[str, Any] = {
            "connection": connection.id,
            "label": connection.label,
            "kind": "balance",
            "currency": CURRENCY,
            "source": SOURCE,
            "balance_usd": float(saved["value"]),
            "updated_at": saved.get("updated_at"),
        }
        if connection.id not in self._fresh:
            row["stale"] = True
        return row

    def due(self, connection: Connection) -> bool:
        checked = self._checked.get(connection.id)
        return checked is None or self._clock() - checked >= self._ttl

    def refresh(self, connection: Connection) -> None:
        connection_id = connection.id
        self._checked[connection_id] = self._clock()
        try:
            value = self._probe(connection_id)
        except Exception:  # noqa: BLE001 - a probe that fails only means "no figure"
            value = None
        if value is None:
            self._fresh.discard(connection_id)
            return
        self._fresh.add(connection_id)
        self._store.put(
            "balance", connection_id, {"value": value, "updated_at": self._now().isoformat()}
        )
