"""Appending channel cards to the run logs the threads show."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterable
from typing import Any

from .repository import Channel, Message, now


class ChannelEventsMixin:
    """Appending channel cards to the run logs the threads show."""

    #: Provided by ``ChannelService``.
    _manager: Any
    _title: Callable[[str], str]
    _kind: Callable[[str], str]

    def _event_scope(self, first: str | None, second: str | None) -> dict[str, Any]:
        """Extra event keys for a channel kind; the project channel service adds its scope."""
        return {}

    def _emit_draft(self, message: Message) -> None:
        target = json.loads(message.target or "{}")
        target_session = target.get("session") if isinstance(target, dict) else None
        if isinstance(target_session, str) and target_session:
            to_kind: str | None = self._kind(target_session)
        elif isinstance(target, dict) and isinstance(target.get("new"), dict):
            new_kind = target["new"].get("kind")
            to_kind = new_kind if new_kind in ("reasoning", "worker") else None
        else:
            to_kind = None
        payload = {
            "kind": "draft",
            "draft_id": message.draft_id,
            "message_id": message.id,
            "from": message.from_session,
            "from_title": self._title(message.from_session),
            "from_kind": self._kind(message.from_session),
            "to_kind": to_kind,
            "target": target,
            "text": message.text,
            "status": "draft" if message.status == "draft" else message.status,
            "created_at": message.created_at,
            **self._event_scope(message.from_session, target_session),
        }
        self._append_event(message.from_session, payload)

    def _emit_message(self, message: Message, *, sessions: Iterable[str] | None = None) -> None:
        if message.channel_id is None:
            return
        payload = {
            "kind": message.kind if message.kind in ("gate", "system") else "message",
            "message_id": message.id,
            "channel_id": message.channel_id,
            "from": message.from_session,
            "from_title": self._title(message.from_session),
            "from_kind": self._kind(message.from_session),
            "to": message.to_session,
            "to_title": self._title(message.to_session or ""),
            "to_kind": self._kind(message.to_session) if message.to_session else None,
            "text": message.text,
            "status": message.status,
            "created_at": message.created_at,
            "delivered_at": message.delivered_at,
            **self._event_scope(message.from_session, message.to_session),
        }
        if message.kind == "gate" and message.payload:
            with contextlib.suppress(ValueError):
                payload["gate"] = json.loads(message.payload)
        if message.kind == "gate":
            # A gate result is one card in the target's thread; the worker already has its own.
            members = [message.to_session] if message.to_session else []
        else:
            members = list(sessions) if sessions is not None else [message.from_session]
            if sessions is None and message.to_session:
                members.append(message.to_session)
        for member in dict.fromkeys(members):
            self._append_event(member, payload)

    def _emit_state(
        self,
        channel: Channel,
        status: str,
        *,
        reason: str | None = None,
        notify_only: Iterable[str] | None = None,
    ) -> None:
        payload = {
            "kind": "state",
            "channel_id": channel.id,
            "status": status,
            "reason": reason,
            "members": [
                {"id": member, "title": self._title(member)} for member in channel.members()
            ],
            **self._event_scope(channel.a, channel.b),
        }
        for member in notify_only or channel.members():
            self._append_event(member, payload)

    def _append_event(self, session_id: str, channel_payload: dict[str, Any]) -> None:
        payload = {
            "source": "acp",
            "ts": now(),
            "type": "channel",
            "channel": channel_payload,
        }
        live = self._manager.maybe_get(session_id)
        if live is not None:
            live.append_event(payload)
            return
        # A closed or restored-away session still keeps its history: append the line directly.
        runs_dir = self._manager.runs_dir_of(session_id)
        if runs_dir is None or not (runs_dir / f"{session_id}.meta.json").exists():
            return
        with (runs_dir / f"{session_id}.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
