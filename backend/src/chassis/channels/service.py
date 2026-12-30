"""Channels between two sessions of any kind, plus the delivery loop and the loop guard.

A channel links two sessions (reasoning↔worker, reasoning↔reasoning, worker↔worker). Agents talk
through the chassis tools (``send_message``, ``list_sessions``, ``close_channel``); the user opens
the first message with **Invia** on a draft card. Nothing is delivered silently or in a loop: a busy
target keeps the message pending, the turn-end hook delivers it, and after ``loop_limit`` messages
without a user action the channel pauses and asks.

State is in SQLite (``<state>/channels.sqlite``); the threads show the same messages through
``channel`` events appended to both run logs.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

from ..core import logs
from ..runs.redact import Redactor
from ..runs.schemas import Question, QuestionItem, RunSummary
from ..sessions.constants import REASONING, WORKER
from .delivery import DeliveryMixin
from .drafts import DraftsMixin
from .errors import (
    FINISHED,
    MAX_LIVE_WORKERS,
    REPORT_PAYLOAD,
    STOP_POLL_S,
    STOP_TIMEOUT_S,
    ChannelConflict,
    ChannelError,
    ChannelNotFound,
    clean_title,
    normalise_target,
)
from .events import ChannelEventsMixin
from .repository import Channel, ChannelStore, Message


class ChannelService(ChannelEventsMixin, DeliveryMixin, DraftsMixin):
    """Drafts, channels, delivery and the loop guard for one project."""

    channel_prefix = "ch-"
    draft_prefix = "cd-"

    def __init__(
        self,
        *,
        store: ChannelStore,
        manager: Any,
        root: Path,
        config_file: Path | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        self.store = store
        self._manager = manager
        self._root = Path(root)
        self._meta_dir = getattr(manager, "meta_dir", None)
        #: ``config.toml``: the loop limit is a machine setting.
        self._config_file = Path(config_file) if config_file is not None else None
        self._redactor = redactor or Redactor(())
        #: One lock per target session, so two pumps cannot interleave and reorder messages.
        self._locks: dict[str, asyncio.Lock] = {}
        #: Sessions that wrote to a channel during their current turn (no notice then).
        self._spoke: set[str] = set()

    # -- session view ---------------------------------------------------

    def list_sessions(self, caller_id: str | None = None) -> list[dict[str, Any]]:
        """The open sessions of the project (drafts and closed ones excluded, caller excluded)."""
        out: list[dict[str, Any]] = []
        for summary in self._manager.list_summaries():
            if summary.kind != "session" or summary.hidden:
                continue
            if summary.session_kind == "draft" or summary.run_id == caller_id:
                continue
            if summary.effective_status in FINISHED:
                continue
            out.append(self._session_info(summary))
        return out

    def list_connections(self, caller_id: str | None = None) -> dict[str, Any]:
        """The connections a session may delegate to, and the caller's own one."""
        yours: str | None = None
        if caller_id:
            live = self._manager.maybe_get(caller_id)
            if live is not None:
                yours = live.connection
            else:
                summary = self._manager.maybe_summary(caller_id)
                if summary is not None:
                    yours = summary.connection
        return {"connections": self._manager.connection_choices(self._root), "yours": yours}

    def _session_info(self, summary: RunSummary) -> dict[str, Any]:
        live = self._manager.maybe_get(summary.run_id)
        return {
            "id": summary.run_id,
            "title": self._title(summary.run_id),
            "kind": summary.session_kind or "worker",
            "connection": summary.connection,
            "model": summary.model,
            "busy": bool(live.is_busy()) if live is not None else False,
            "status": "done_pending_check"
            if live is not None and live.done_pending_check
            else summary.effective_status,
        }

    def _title(self, session_id: str) -> str:
        live = self._manager.maybe_get(session_id)
        if live is not None and live.title:
            return cast(str, live.title)
        summary = self._manager.maybe_summary(session_id)
        if summary is not None:
            return summary.title or summary.task or session_id
        return session_id

    def _role(self, session_id: str) -> str:
        """The role a header names; a title is user text and never goes in it."""
        live = self._manager.maybe_get(session_id)
        kind = cast(str, live.kind) if live is not None else None
        if not kind:
            summary = self._manager.maybe_summary(session_id)
            kind = summary.session_kind if summary is not None else None
        if kind == REASONING:
            return "lead"
        if kind:
            return "worker"
        return "session"

    # -- tool handlers (called from the registry) -----------------------

    async def send_message(self, from_id: str, to: Any, text: str) -> dict[str, Any]:
        """A ``send_message`` call: queue on an open channel, or open a draft for the user."""
        caller = self._manager.maybe_get(from_id)
        if caller is None:
            raise ChannelConflict("this session is not open any more")
        self._spoke.add(from_id)
        body = self._clean_text(text)
        target = normalise_target(to)
        if isinstance(target, dict) and "new" in target:
            return {"status": "draft", **self._create_draft(from_id, target, body)}
        if isinstance(target, dict) and "channel" in target:
            return await self._send_on_channel(from_id, str(target["channel"]), body)
        session_id = str(target["session"])
        if session_id == from_id:
            raise ChannelConflict("a session cannot send a message to itself")
        target_session = self._manager.maybe_get(session_id)
        summary = self._manager.maybe_summary(session_id)
        if target_session is None and summary is None:
            raise ChannelNotFound(f"unknown session: {session_id}")
        if summary is not None and summary.effective_status in FINISHED:
            raise ChannelConflict("that session is closed; the user must reopen it")
        if target_session is not None and target_session.status in FINISHED:
            raise ChannelConflict("that session is closed; the user must reopen it")
        channel = self.store.channel_between(from_id, session_id)
        if channel is None:
            if self._kind(session_id) != WORKER:
                return {"status": "draft", **self._create_draft(from_id, target, body)}
            # An existing worker: no draft, the channel opens and the message goes.
            self._check_worker_cap()
            channel = self.store.create_channel(
                f"{self.channel_prefix}{secrets.token_hex(4)}", from_id, session_id, from_id
            )
            self._take_worker(session_id, from_id)
            logs.event(
                "channels",
                "channel.opened",
                level=logs.AI_SUPP,
                session=from_id,
                channel=channel.id,
            )
        if channel.status == "paused":
            raise ChannelConflict(
                "this channel is paused by the user: stop and wait, do not retry "
                "(the user resumes it)"
            )
        return await self._enqueue(channel, from_id, body)

    def has_lead(self, worker_id: str) -> bool:
        """Whether an open lead owns this worker."""
        return self._owner(worker_id) is not None

    async def ask_user(self, from_id: str, questions: list[QuestionItem]) -> Question:
        """Record the question on the session (the tool validated it)."""
        session = self._manager.maybe_get(from_id)
        if session is None:
            raise ChannelConflict("this session is not open any more")
        return cast(Question, await session.ask_question(questions))

    async def set_title(self, session_id: str, title: Any) -> dict[str, Any]:
        """Name a lead conversation for the agent; a title the user typed is kept."""
        session = self._manager.maybe_get(session_id)
        if session is None:
            raise ChannelConflict("this session is not open any more")
        clean = clean_title(title)
        if not clean:
            raise ChannelError("a title needs some text")
        if session.title_by_user:
            logs.event("channels", "session.titled", level=logs.AI_SUPP, session=session_id)
            return {
                "status": "kept",
                "title": session.title,
                "reason": "the user named this session",
            }
        await session.set_title(clean)
        logs.event("channels", "session.titled", level=logs.AI_SUPP, session=session_id)
        return {"status": "ok", "title": clean}

    async def close_channel_tool(
        self, from_id: str, channel_id: str, reason: str | None = None
    ) -> dict[str, Any]:
        channel = self.store.get_channel(str(channel_id))
        if channel is None or not channel.includes(from_id):
            raise ChannelNotFound(f"unknown channel: {channel_id}")
        if self._kind(from_id) == WORKER and channel.opened_by != from_id:
            raise ChannelConflict(
                "only the session that opened this channel can close it: "
                "use report_done when your work is finished"
            )
        if channel.status == "paused":
            raise ChannelConflict("this channel is paused by the user: stop and wait, do not retry")
        await self.close(channel.id, reason or "closed by a session")
        return {"status": "closed", "channel": channel.id}

    async def deliver_gate(self, worker_id: str, gate: dict[str, Any]) -> None:
        """Send a gate result to the worker's reasoning session, without a card or a draft."""
        payload = json.dumps(gate, ensure_ascii=False)
        text = f"{gate.get('summary') or 'checkpoint'} ({'ok' if gate.get('ok') else 'failed'})"
        channel = self._owner_channel(worker_id)
        target = channel.other(worker_id) if channel is not None else None
        if channel is None or not target:
            return
        message = self.store.add_message(
            channel_id=channel.id,
            from_session=worker_id,
            to_session=target,
            kind="gate",
            text=text,
            status="pending",
            payload=payload,
        )
        self._emit_message(message, sessions=[target])
        logs.event(
            "channels",
            "gate.message",
            level=logs.AI_SUPP,
            session=worker_id,
            channel=channel.id,
            message=message.id,
        )
        await self.pump(target)

    # -- the end of a worker's job ----------------------------

    def _owner(self, worker_id: str) -> str | None:
        """The open session a worker works for; writing to a worker does not make one its owner."""
        owner = self.store.owner_of(worker_id)
        if owner is None:
            # A worker of an older chassis: the first session that opened a channel to it.
            opened = [
                channel
                for channel in self.store.channels_for(worker_id)
                if channel.opened_by != worker_id
            ]
            owner = (
                min(opened, key=lambda channel: channel.created_at).opened_by if opened else None
            )
        if owner is None:
            return None
        live = self._manager.maybe_get(owner)
        if live is not None:
            return None if live.status in FINISHED else owner
        summary = self._manager.maybe_summary(owner)
        return owner if summary is not None and summary.effective_status not in FINISHED else None

    def _take_worker(self, session_id: str, owner: str) -> None:
        """*owner* opened this channel: a worker nobody has open works for it from now on."""
        if self._kind(session_id) == WORKER and self._owner(session_id) in (None, owner):
            self.store.set_owner(session_id, owner)

    def _owner_channel(self, worker_id: str) -> Channel | None:
        """The live channel between a worker and the session it works for."""
        owner = self._owner(worker_id)
        return self.store.channel_between(owner, worker_id) if owner is not None else None

    def _check_worker_cap(self) -> None:
        running = [
            session
            for session in self._manager.live_sessions()
            if session.kind == WORKER and self._owner(session.id) is not None
        ]
        if len(running) >= MAX_LIVE_WORKERS:
            raise ChannelError(
                f"{MAX_LIVE_WORKERS} workers are running: close one with close_worker first"
            )

    async def report_done(self, worker_id: str, text: Any) -> dict[str, Any]:
        """The final report of a worker: delivered to its opener, the worker waits for the check."""
        worker = self._manager.maybe_get(worker_id)
        channel = self._owner_channel(worker_id)
        if worker is None or channel is None:
            raise ChannelConflict("no session opened you over a channel: answer in this session")
        if channel.status == "paused":
            raise ChannelConflict("this channel is paused by the user: stop and wait, do not retry")
        result = await self._enqueue(
            channel, worker_id, self._clean_text(text), payload=REPORT_PAYLOAD
        )
        await worker.mark_done_pending_check()
        self._manager.note_session_end(worker_id, "report_done")
        return {**result, "worker_status": "done_pending_check"}

    async def close_worker(
        self, from_id: str, session_id: Any, reason: str | None = None
    ) -> dict[str, Any]:
        """Close a worker that *from_id* opened: channel closed, engine stopped, session done."""
        target = str(session_id)
        if self._kind(target) != WORKER or self._owner(target) != from_id:
            raise ChannelConflict("you did not open that worker: only its opener can close it")
        channel = self.store.channel_between(from_id, target)
        if channel is not None:
            await self.close(channel.id, reason or "worker closed by its lead")
        await self._manager.close(target)
        return {"status": "closed", "session": target}

    async def _note_missing_report(self, session: Any) -> None:
        """A worker turn ended with no report and no message to its opener: tell it, once."""
        spoke = session.id in self._spoke
        self._spoke.discard(session.id)
        if session.kind != WORKER or session.done_pending_check or spoke:
            return
        channel = self._owner_channel(session.id)
        if channel is None or channel.status != "open":
            return
        last = " ".join(session.last_text.split())[:300] or "none"
        title = self._title(session.id)
        if session.last_denied:
            cancel = (
                " and its agent cancelled the turn"
                if session.last_stop_reason == "cancelled"
                else ""
            )
            text = (
                f"worker {title} stopped without a report: you denied {session.last_denied}"
                f"{cancel}. Its last message: {last}"
            )
        elif session.last_stop_reason == "cancelled":
            text = (
                f"worker {title} stopped without a report: its turn was cancelled. "
                f"Its last message: {last}"
            )
        else:
            text = f"worker {title} ended its turn without a final report. Its last message: {last}"
        await self._enqueue(channel, session.id, text, kind="system")

    # -- opening and delivering -----------------------------------------

    # -- the loop guard -------------------------------------------------

    # -- user controls --------------------------------------------------

    async def send_now(self, message_id: int) -> dict[str, Any]:
        message = self._message(message_id)
        if message.status != "pending":
            raise ChannelConflict(f"this message is {message.status}, not pending")
        channel = self._channel_of(message)
        if channel.status == "closed":
            raise ChannelConflict("this channel is closed")
        if channel.status == "paused":
            raise ChannelConflict("this channel is paused; resume it first")
        target_id = message.to_session or ""
        session = self._manager.maybe_get(target_id)
        if session is None:
            raise ChannelNotFound("the target session is not open")
        self.note_user_action(channel.a)
        if session.is_busy():
            await self._manager.interrupt(target_id)
            for _ in range(int(STOP_TIMEOUT_S / STOP_POLL_S)):
                if not session.is_busy():
                    break
                await asyncio.sleep(STOP_POLL_S)
            if session.is_busy():
                raise ChannelConflict("the target did not stop; the message stays pending")
        self.store.update_message(message.id, priority=1)
        await self.pump(target_id, reason="send now")
        current = self.store.get_message(message.id) or message
        return {"id": current.id, "status": current.status}

    def edit(self, message_id: int, text: str) -> dict[str, Any]:
        message = self._message(message_id)
        if message.status not in ("pending", "draft"):
            raise ChannelConflict(f"this message is {message.status}; it cannot be edited")
        body = self._clean_text(text)
        updated = self.store.update_message(message.id, text=body)
        assert updated is not None
        self._reset_loop(updated)
        if updated.status == "draft":
            self._emit_draft(updated)
        else:
            self._emit_message(updated)
        logs.event(
            "channels",
            "message.edited",
            level=logs.AI_SUPP,
            session=updated.from_session,
            message=updated.id,
        )
        return {"id": updated.id, "status": updated.status}

    def cancel_draft(self, draft_id: str) -> dict[str, Any]:
        """Drop a draft. A draft already dropped answers ok: the click was repeated."""
        message = self.store.get_draft(str(draft_id))
        if message is None:
            raise ChannelNotFound(f"unknown draft: {draft_id}")
        if message.status == "dropped":
            return {"id": message.id, "status": "dropped"}
        if message.status != "draft":
            raise ChannelConflict(f"this draft is not waiting any more ({message.status})")
        return self.drop(message.id)

    def drop(self, message_id: int) -> dict[str, Any]:
        message = self._message(message_id)
        if message.status not in ("pending", "draft"):
            raise ChannelConflict(f"this message is {message.status}; it cannot be dropped")
        updated = self.store.update_message(
            message.id, status="dropped", last_error="dropped by the user"
        )
        assert updated is not None
        self._reset_loop(updated)
        if updated.status == "draft" or updated.channel_id is None:
            self._emit_draft(updated)
        else:
            self._emit_message(updated)
        logs.event(
            "channels",
            "message.dropped",
            level=logs.AI_SUPP,
            session=updated.from_session,
            message=updated.id,
        )
        return {"id": updated.id, "status": "dropped"}

    async def pause(self, channel_id: str) -> dict[str, Any]:
        channel = self._channel(channel_id)
        self.note_user_action(channel.a)
        updated = self._pause(channel, "paused by the user") or channel
        return self._channel_payload(updated)

    async def resume(self, channel_id: str) -> dict[str, Any]:
        channel = self._channel(channel_id)
        if channel.status == "closed":
            raise ChannelConflict("this channel is closed")
        channel = self.store.set_channel_status(channel.id, "open") or channel
        self.note_user_action(channel.a)
        self._emit_state(channel, "open", reason="resumed by the user")
        for member in channel.members():
            await self.pump(member, reason="channel resumed")
        return self._channel_payload(channel)

    async def close(self, channel_id: str, reason: str | None = None) -> dict[str, Any]:
        channel = self._channel(channel_id)
        if channel.status == "closed":
            return self._channel_payload(channel)
        dropped = self.store.drop_pending(channel.id, reason or "the channel was closed")
        channel = self.store.set_channel_status(channel.id, "closed") or channel
        for message in dropped:
            self._emit_message(message)
        self._emit_state(channel, "closed", reason=reason or "closed by the user")
        logs.event(
            "channels",
            "channel.closed",
            level=logs.AI_SUPP,
            channel=channel.id,
            dropped=len(dropped),
        )
        return self._channel_payload(channel)

    async def session_closed(self, session_id: str) -> None:
        """A member session closed: its channels close and pending messages are dropped (kept)."""
        for channel in self.store.channels_for(session_id):
            if channel.status == "closed":
                continue
            dropped = self.store.drop_pending(channel.id, "a member session closed")
            channel = self.store.set_channel_status(channel.id, "closed") or channel
            for message in dropped:
                self._emit_message(message)
            self._emit_state(
                channel, "closed", reason="a member session closed", notify_only=channel.members()
            )

    async def on_turn_end(self, session: Any) -> None:
        """A turn ended: tell the opener of a worker that stopped without a report; deliver."""
        await self._note_missing_report(session)
        await self.pump(session.id, reason="turn end")

    # -- API payloads ---------------------------------------------------

    def channels(self, session_id: str | None = None) -> list[dict[str, Any]]:
        channels = (
            self.store.channels_for(session_id)
            if session_id is not None
            else self.store.list_channels()
        )
        return [self._channel_payload(channel) for channel in channels]

    def messages(self, channel_id: str) -> list[dict[str, Any]]:
        channel = self._channel(channel_id)
        return [
            {
                "id": message.id,
                "kind": message.kind,
                "from": message.from_session,
                "from_title": self._title(message.from_session),
                "text": message.text,
                "status": message.status,
                "created_at": message.created_at,
                "delivered_at": message.delivered_at,
            }
            for message in self.store.messages_for(channel.id)
        ]

    def targets(self, session_id: str | None = None) -> list[dict[str, Any]]:
        return self.list_sessions(session_id)

    def _channel_payload(self, channel: Channel) -> dict[str, Any]:
        pending = len(self.store.pending_for_channel(channel.id))
        return {
            "id": channel.id,
            "status": channel.status,
            "members": [
                {"id": member, "title": self._title(member), "kind": self._kind(member)}
                for member in channel.members()
            ],
            "pending": pending,
            "auto_messages": channel.auto_messages,
            "loop_limit": self._loop_limit(),
            "opened_by": channel.opened_by,
            "created_at": channel.created_at,
            "updated_at": channel.updated_at,
            "last_message_at": self.store.last_message_at(channel.id),
        }

    def _kind(self, session_id: str) -> str:
        live = self._manager.maybe_get(session_id)
        if live is not None:
            return cast(str, live.kind)
        summary = self._manager.maybe_summary(session_id)
        if summary is not None and summary.session_kind:
            return cast(str, summary.session_kind)
        return "worker"

    # -- events ---------------------------------------------------------

    # -- helpers --------------------------------------------------------

    def _pause(
        self,
        channel: Channel,
        reason: str,
        *,
        notify_only: Iterable[str] | None = None,
    ) -> Channel | None:
        if channel.status == "closed":
            return channel
        updated = self.store.set_channel_status(channel.id, "paused") or channel
        self._emit_state(updated, "paused", reason=reason, notify_only=notify_only)
        logs.event(
            "channels",
            "channel.paused",
            level=logs.AI_SUPP,
            channel=updated.id,
            reason=reason,
        )
        return updated

    def _channel(self, channel_id: str) -> Channel:
        channel = self.store.get_channel(str(channel_id))
        if channel is None:
            raise ChannelNotFound(f"unknown channel: {channel_id}")
        return channel

    def _message(self, message_id: int) -> Message:
        message = self.store.get_message(int(message_id))
        if message is None:
            raise ChannelNotFound(f"unknown message: {message_id}")
        return message

    def _reset_loop(self, message: Message) -> None:
        """A user's edit or drop is an action on the channel: the loop counter goes back to 0."""
        if not message.channel_id:
            return
        channel = self.store.get_channel(message.channel_id)
        if channel is not None and channel.status != "closed":
            self.note_user_action(channel.a)

    def _channel_of(self, message: Message) -> Channel:
        if message.channel_id is None:
            raise ChannelConflict("this message is still a draft")
        return self._channel(message.channel_id)

    def _clean_text(self, text: Any) -> str:
        if not isinstance(text, str) or not text.strip():
            raise ChannelError("a message needs some text")
        body = text.strip()
        if len(body) > 8000:
            raise ChannelError("a message is limited to 8000 characters")
        return body


__all__ = [
    "ChannelConflict",
    "ChannelError",
    "ChannelNotFound",
    "ChannelService",
    "ChannelStore",
]
