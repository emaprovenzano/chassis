"""Delivering messages to the target session, one turn at a time, and the loop guard."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core import logs, projectconf, userdirs
from ..runs.redact import Redactor
from ..sessions.errors import EngineStartError, SessionClosed, SessionNotFound, TurnInProgress
from .errors import (
    FINISHED,
    REPORT_PAYLOAD,
    ChannelConflict,
    ChannelNotFound,
)
from .repository import Channel, ChannelStore, Message


class DeliveryMixin:
    """Delivering messages to the target session, one turn at a time, and the loop guard."""

    #: Provided by ``ChannelService`` and the other mixins.
    store: ChannelStore
    _manager: Any
    _config_file: Path | None
    _redactor: Redactor
    _locks: dict[str, asyncio.Lock]
    _title: Callable[[str], str]
    _role: Callable[[str], str]
    _pause: Callable[..., Channel | None]
    _emit_message: Callable[..., None]

    async def _send_on_channel(self, from_id: str, channel_id: str, text: str) -> dict[str, Any]:
        channel = self.store.get_channel(channel_id)
        if channel is None or not channel.includes(from_id):
            raise ChannelNotFound(f"unknown channel: {channel_id}")
        if channel.status == "closed":
            raise ChannelConflict("this channel is closed")
        if channel.status == "paused":
            raise ChannelConflict("this channel is paused by the user: stop and wait, do not retry")
        other = channel.other(from_id)
        if not other:
            raise ChannelConflict("this channel has no other member")
        return await self._enqueue(channel, from_id, text, target=other)

    async def _enqueue(
        self,
        channel: Channel,
        from_id: str,
        text: str,
        *,
        target: str | None = None,
        kind: str = "message",
        payload: str | None = None,
    ) -> dict[str, Any]:
        other = target or channel.other(from_id)
        if not other:
            raise ChannelConflict("this channel has no other member")
        message = self.store.add_message(
            channel_id=channel.id,
            from_session=from_id,
            to_session=other,
            text=text,
            status="pending",
            kind=kind,
            payload=payload,
        )
        self._emit_message(message)
        logs.event(
            "channels",
            "message.queued",
            level=logs.AI_SUPP,
            session=from_id,
            channel=channel.id,
            message=message.id,
        )
        await self.pump(other)
        current = self.store.get_message(message.id) or message
        return {"status": current.status, "channel": channel.id, "message": current.id}

    def _delivery_allowed(self, channel: Channel) -> bool:
        """Whether *channel* may deliver now; the project service checks trust here."""
        return True

    async def pump(self, target_id: str, *, reason: str = "") -> None:
        """Deliver the pending messages of *target_id* in order, as far as it is idle."""
        lock = self._locks.setdefault(target_id, asyncio.Lock())
        async with lock:
            await self._pump_locked(target_id, reason)

    async def _pump_locked(self, target_id: str, reason: str) -> None:
        while True:
            message = self.store.next_pending(target_id)
            if message is None:
                return
            channel = self.store.get_channel(message.channel_id) if message.channel_id else None
            if channel is None or channel.status == "closed":
                return
            if channel.status == "paused" and message.kind != "gate":
                return
            if not self._delivery_allowed(channel):
                return
            session = self._manager.maybe_get(target_id)
            if session is None or session.status in FINISHED or session.error:
                self.store.update_message(
                    message.id, attempts=message.attempts + 1, last_error="the target is closed"
                )
                self._pause(
                    channel,
                    "the target session is closed",
                    notify_only=(channel.a, channel.b),
                )
                return
            if session.is_busy():
                return
            try:
                await self._manager.deliver(target_id, self._injected_text(message, channel))
            except TurnInProgress:
                return
            except (SessionClosed, SessionNotFound) as exc:
                self.store.update_message(
                    message.id, attempts=message.attempts + 1, last_error=str(exc)
                )
                self._pause(
                    channel,
                    "the target session is closed",
                    notify_only=(channel.a, channel.b),
                )
                return
            except EngineStartError as exc:
                self.store.update_message(
                    message.id, attempts=message.attempts + 1, last_error=str(exc)
                )
                self._pause(
                    channel,
                    "the target session could not start",
                    notify_only=(channel.a, channel.b),
                )
                return
            except Exception as exc:  # never lose a message to an unexpected failure
                self.store.update_message(
                    message.id,
                    attempts=message.attempts + 1,
                    last_error=self._redactor.text(str(exc)),
                )
                logs.event(
                    "channels",
                    "deliver.failed",
                    level=logs.AI_SUPP,
                    session=target_id,
                    message=message.id,
                    reason=reason or "-",
                    error=self._redactor.text(str(exc))[:200],
                )
                return
            self.store.mark_delivered(message.id)
            delivered = self.store.get_message(message.id) or message
            self._emit_message(delivered)
            if delivered.kind == "message":
                self._count(channel.id)
            logs.event(
                "channels",
                "message.delivered",
                level=logs.AI_SUPP,
                session=target_id,
                channel=channel.id,
                message=delivered.id,
            )

    def _injected_text(self, message: Message, channel: Channel) -> str:
        report = message.payload == REPORT_PAYLOAD
        label = "gate" if message.kind == "gate" else "final report" if report else "message"
        # The sender is named by its role, never by its title: a title is user text and, in a
        # header, it reads as an instruction.
        text = (
            f"[{label} from the {self._role(message.from_session)} {message.from_session}"
            f" · channel {channel.id}]\n\n{message.text}"
        )
        if report:
            text += (
                "\n\nVerify the result, then call `close_worker` "
                "or send the worker what is missing."
            )
        return text

    def _loop_limit(self) -> int:
        if self._config_file is None:
            return projectconf.DEFAULT_LOOP_LIMIT
        return userdirs.loop_limit(self._config_file)

    def _count(self, channel_id: str) -> None:
        channel = self.store.get_channel(channel_id)
        if channel is None or channel.status != "open":
            return
        count = channel.auto_messages + 1
        limit = self._loop_limit()
        self.store.touch(channel.id, auto_messages=count)
        if count >= limit:
            self._pause(
                channel,
                f"loop guard: {count} messages without a user action (limit {limit})",
            )

    def note_user_action(self, session_id: str) -> None:
        """Any user action in a member session resets its channels' loop counters."""
        self.store.reset_closed(session_id)
        for channel in self.store.channels_for(session_id):
            if channel.status == "closed" or channel.auto_messages == 0:
                continue
            self.store.touch(channel.id, auto_messages=0)
            logs.event(
                "channels",
                "loop.reset",
                level=logs.AI_SUPP,
                session=session_id,
                channel=channel.id,
            )
