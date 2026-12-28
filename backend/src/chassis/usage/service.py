"""Usage sources: which ones apply to a connection, and the ``/api/usage`` payload.

Which source a connection has comes from its harness row (``usage = "claude-limits"`` or
``"opencode-stats"``) and from its endpoint host (a DeepSeek endpoint has a balance), never from
its id:

- ``claude-limits``: the plan windows of the subscription, from the rate-limit lines of sessions
  (and, if the user set one, a statusline file);
- ``opencode-stats``: the Go plan windows (5h, week, month) when the Console account has them,
  else ``opencode stats``;
- ``antigravity-quota``: the Gemini and Claude/GPT windows of ``agy usage``;
- ``deepseek-balance``: the account balance, read in the probe child so the key never enters this
  process.

The last good figures are saved to ``<state>/usage.json``, so the UI keeps showing them, marked
stale, when a source is silent or unreachable.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..connections.catalog import ConnectionCatalog
from ..connections.connection import BALANCE_HOST, Connection
from ..core import logs
from .sources import UsageSource
from .sources.antigravity import AntigravityUsageSource
from .sources.claude_limits import ClaudeLimitsSource
from .sources.deepseek import BALANCE_TTL_S, BalanceProbe, DeepSeekBalanceSource
from .sources.opencode import OpenCodeStatsSource
from .store import UsageStore


def _host(connection: Connection) -> str:
    return (connection.endpoint or "").split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]


def _start_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="chassis-usage", daemon=True).start()


class UsageService:
    """Build the ``/api/usage`` payload from the sources that apply to each connection."""

    def __init__(
        self,
        catalog: ConnectionCatalog,
        *,
        statusline_file: Path | None = None,
        balance_probe: BalanceProbe | None = None,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
        cache_ttl_s: float = BALANCE_TTL_S,
        store_file: Path | None = None,
        start: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        self._catalog = catalog
        clock = clock or time.monotonic
        now = now or (lambda: datetime.now(UTC))
        store = UsageStore(store_file)
        self._start = start or _start_thread
        self._lock = threading.Lock()
        self._refreshing = False
        self._claude = ClaudeLimitsSource(store, statusline_file=statusline_file, now=now)
        self._balance = DeepSeekBalanceSource(
            store, probe=balance_probe, clock=clock, now=now, ttl_s=cache_ttl_s
        )
        self._stats = OpenCodeStatsSource(store, clock=clock, ttl_s=cache_ttl_s)
        self._antigravity = AntigravityUsageSource(store, clock=clock, ttl_s=cache_ttl_s)
        self._by_name: dict[str, UsageSource] = {
            "claude-limits": self._claude,
            "opencode-stats": self._stats,
            "antigravity-quota": self._antigravity,
        }

    def usage(self) -> dict[str, Any]:
        """Return the ``/api/usage`` body; never contains secrets."""
        pairs: list[tuple[UsageSource, Connection]] = []
        for connection in self._catalog.connections():
            source = self._source_for(connection)
            if source is None or not self._catalog.is_configured(connection):
                continue
            pairs.append((source, connection))
        if any(source.due(connection) for source, connection in pairs):
            with self._lock:
                start_job = not self._refreshing
                if start_job:
                    self._refreshing = True
            if start_job:
                self._start(lambda: self._refresh_job(pairs))
        # Read before the rows: a job that ends while they are built must still be asked about.
        refreshing = self._refreshing
        rows: list[dict[str, Any]] = []
        for source, connection in pairs:
            row = source.entry(connection)
            if row is not None:
                rows.append(row)
        return {"connections": rows, "refreshing": refreshing}

    def _refresh_job(self, pairs: list[tuple[UsageSource, Connection]]) -> None:
        try:
            for source, connection in pairs:
                try:
                    if not source.due(connection):
                        continue
                    source.refresh(connection)
                except Exception as exc:  # noqa: BLE001 - one failed source never stops the rest
                    logs.event(
                        "usage",
                        "usage.refresh_failed",
                        level=logs.AI_SUPP,
                        source=type(source).__name__,
                        error=type(exc).__name__,
                    )
        finally:
            with self._lock:
                self._refreshing = False

    def record_rate_limit(self, connection_id: str, payload: dict[str, Any]) -> None:
        """Record one ``rate_limit`` line of a session."""
        self._claude.record(connection_id, payload)

    def _source_for(self, connection: Connection) -> UsageSource | None:
        if _host(connection) == BALANCE_HOST:
            return self._balance
        if connection.endpoint:
            return None  # another server: the subscription's windows are not its figures
        harness = self._catalog.harness_table().find(connection.harness)
        return self._by_name.get(harness.usage) if harness is not None else None
