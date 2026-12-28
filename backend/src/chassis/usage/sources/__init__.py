"""One small class per usage source; the service picks which apply to a connection."""

from __future__ import annotations

from typing import Any, Protocol

from ...connections.connection import Connection


class UsageSource(Protocol):
    """A way to read how much of an account a connection has used."""

    def entry(self, connection: Connection) -> dict[str, Any] | None:
        """The ``/api/usage`` row of *connection* from what is known now.

        Never runs a command and never uses the network.
        """
        ...

    def due(self, connection: Connection) -> bool:
        """Whether the last attempt is older than the TTL, or there was none."""
        ...

    def refresh(self, connection: Connection) -> None:
        """Read the source now (blocking) and keep the result."""
        ...
