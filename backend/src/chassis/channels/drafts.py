"""Drafts: a first message waits for the user's Invia before a channel opens."""

from __future__ import annotations

import json
import secrets
from collections.abc import Awaitable, Callable
from typing import Any, cast

from ..connections.connection import UnknownConnection
from ..core import logs
from ..runs.schemas import KINDS
from ..sessions.constants import WORKER
from ..sessions.errors import SessionError
from .errors import (
    FINISHED,
    PRESETS_GONE,
    ChannelConflict,
    ChannelError,
    ChannelNotFound,
    DraftChanged,
    clean_title,
    from_session_error,
    optional_str,
    title_of,
)
from .gates import spec_workplace
from .repository import ChannelStore, Message


class DraftsMixin:
    """Drafts: a first message waits for the user's Invia before a channel opens."""

    #: Provided by ``ChannelService``: raises when too many workers are running.
    _check_worker_cap: Callable[[], None]
    #: Provided by ``ChannelService``: records who a new worker works for.
    _take_worker: Callable[[str, str], None]
    #: Provided by ``ChannelService`` and the other mixins.
    store: ChannelStore
    channel_prefix: str
    draft_prefix: str
    _manager: Any
    _root: Any
    _meta_dir: Any
    _title: Callable[[str], str]
    _clean_text: Callable[[Any], str]
    _emit_draft: Callable[[Message], None]
    _emit_message: Callable[..., None]
    pump: Callable[..., Awaitable[None]]
    note_user_action: Callable[[str], None]

    def _create_draft(self, from_id: str, target: dict[str, Any], text: str) -> dict[str, Any]:
        self._check_target(from_id, target, text)
        if "new" in target:
            # The card shows what Send starts: the sender's own choice when the target names none.
            connection, model, _ = self._new_choice(from_id, target["new"])
            chosen = {"connection": connection, "model": model}
            asked = {k: v for k, v in target["new"].items() if k != "start"}
            new = {**asked, **{k: v for k, v in chosen.items() if v}}
            target = {"new": {**new, **self._start_of(new)}}
        draft_id = f"{self.draft_prefix}{secrets.token_hex(4)}"
        message = self.store.add_message(
            from_session=from_id,
            text=text,
            status="draft",
            draft_id=draft_id,
            target=json.dumps(target, ensure_ascii=False),
        )
        self._emit_draft(message)
        logs.event(
            "channels",
            "draft.created",
            level=logs.AI_SUPP,
            session=from_id,
            message=message.id,
        )
        return self.get_draft(draft_id)

    def _start_of(self, new: dict[str, Any]) -> dict[str, Any]:
        """What a worker of a spec starts as, for the card: its title and its workplace."""
        spec = self._spec_of(new, str(new.get("kind") or "reasoning"))
        if spec is None:
            return {}
        info, workplace = spec_workplace(self._meta_dir, self._root, spec)
        start = {
            "spec": info.path.stem,
            "repos": list(info.repos),
            "branch": info.branch,
            "folder": str(workplace),
        }
        return {"title": clean_title(info.heading), "start": start}

    def _check_target(self, sender: str, target: dict[str, Any], text: str) -> None:
        """Validate what can be validated before the user presses Invia."""
        if "new" in target:
            new = target["new"]
            if not isinstance(new, dict):
                raise ChannelError("the new target must be an object")
            if new.get("preset"):
                raise ChannelError(PRESETS_GONE)
            if "title" in new and not clean_title(new.get("title")):
                raise ChannelError("the new session's title must be text")
            kind = new.get("kind") or "reasoning"
            if kind not in KINDS:
                raise ChannelError(f"unknown session kind: {kind}")
            spec = self._spec_of(new, kind)
            if spec is not None:
                spec_workplace(self._meta_dir, self._root, spec)
            if kind == WORKER:
                self._check_worker_cap()
            # Connection, model and effort are checked now, with the ids to use.
            try:
                self._manager.check_choice(*self._new_choice(sender, new))
            except SessionError as exc:
                raise from_session_error(exc) from None
            return
        if "session" not in target:
            raise ChannelError('the target must be {"session": id}, {"channel": id} or {"new": …}')

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        message = self.store.get_draft(str(draft_id))
        if message is None:
            raise ChannelNotFound(f"unknown draft: {draft_id}")
        return self._draft_payload(message)

    async def confirm_draft(
        self, draft_id: str, *, target: dict[str, Any] | None = None, text: str | None = None
    ) -> dict[str, Any]:
        draft = self.store.get_draft(str(draft_id))
        if draft is None:
            raise ChannelNotFound(f"unknown draft: {draft_id}")
        if draft.status != "draft":
            raise ChannelConflict(f"this draft is not waiting any more ({draft.status})")
        sender = draft.from_session
        stored = json.loads(draft.target or "{}")
        chosen = target or stored
        if (
            isinstance(chosen, dict)
            and isinstance(chosen.get("new"), dict)
            and isinstance(stored, dict)
            and isinstance(stored.get("new"), dict)
        ):
            kept = {
                key: stored["new"][key]
                for key in ("title", "spec")
                if key not in chosen["new"] and key in stored["new"]
            }
            if kept:
                chosen = {**chosen, "new": {**chosen["new"], **kept}}
        body = self._clean_text(text) if text is not None else draft.text
        self._check_target(sender, chosen, body)
        shown = stored.get("new") if isinstance(stored, dict) else None
        if isinstance(shown, dict) and shown.get("start") and "spec" in chosen.get("new", {}):
            now = self._start_of(chosen["new"])
            if any(now[key] != shown.get(key) for key in now):
                raise DraftChanged("the spec changed after this draft: ask the lead for a new one")
        # A new worker is a normal session too: its message goes on the channel like
        # any other, so there is no kickoff to fold it into.
        target_id = await self._resolve_target(sender, chosen, body)
        channel = self.store.find_channel(sender, target_id)
        if channel is not None and channel.status == "paused":
            raise ChannelConflict("this channel is paused; the user must resume it")
        if channel is None or channel.status == "closed":
            channel = self.store.create_channel(
                f"{self.channel_prefix}{secrets.token_hex(4)}", sender, target_id, sender
            )
            logs.event(
                "channels",
                "channel.opened",
                level=logs.AI_SUPP,
                session=sender,
                channel=channel.id,
            )
        self._take_worker(target_id, sender)
        message = self.store.confirm_draft(
            draft.id, channel_id=channel.id, to_session=target_id, text=body
        )
        if message is None:  # pragma: no cover - status checked above
            raise ChannelConflict("the draft changed while sending it")
        self.note_user_action(sender)
        self._emit_message(message)
        logs.event(
            "channels",
            "draft.confirmed",
            level=logs.AI_SUPP,
            session=sender,
            channel=channel.id,
            message=message.id,
        )
        await self.pump(target_id, reason="draft confirmed")
        current = self.store.get_message(message.id) or message
        return {
            "draft_id": draft.draft_id,
            "channel": channel.id,
            "message": current.id,
            "status": current.status,
            "to": target_id,
        }

    async def _resolve_target(self, sender: str, chosen: dict[str, Any], text: str) -> str:
        if "new" in chosen:
            return await self._create_target(sender, chosen["new"], text)
        session_id = str(chosen.get("session") or "")
        if not session_id:
            raise ChannelError("the target names no session")
        if session_id == sender:
            raise ChannelConflict("a session cannot open a channel with itself")
        summary = self._manager.maybe_summary(session_id)
        live = self._manager.maybe_get(session_id)
        if summary is None and live is None:
            raise ChannelNotFound(f"unknown session: {session_id}")
        if (summary is not None and summary.effective_status in FINISHED) or (
            live is not None and live.status in FINISHED
        ):
            raise ChannelConflict("that session is closed")
        return session_id

    def _new_choice(
        self, sender: str, new: dict[str, Any]
    ) -> tuple[str | None, str | None, str | None]:
        """The connection, model and effort of a ``new`` target, filled from the sender."""
        connection = optional_str(new.get("connection"))
        model = optional_str(new.get("model"))
        effort = optional_str(new.get("effort"))
        if connection is None or model is None:
            # No default model. Without an explicit one the new session runs on the
            # models of the session that opened the channel.
            origin = self._manager.maybe_summary(sender)
            if origin is not None:
                connection = connection or origin.connection
                model = model or origin.model
        return connection, model, effort

    def _spec_of(self, new: dict[str, Any], kind: str) -> str | None:
        """The spec of a ``new`` target, after the checks both callers share."""
        if "spec" not in new:
            return None
        if kind != WORKER:
            raise ChannelError("only a worker starts from a spec")
        spec = new.get("spec")
        if not isinstance(spec, str) or not spec.strip():
            raise ChannelError("the new session's spec must be text")
        if self._meta_dir is None:
            raise ChannelError("this project has no chassis folder")
        return spec

    async def _create_target(self, sender: str, new: Any, text: str) -> str:
        if not isinstance(new, dict):
            raise ChannelError("the new target must be an object")
        if new.get("preset"):
            raise ChannelError(PRESETS_GONE)
        kind = str(new.get("kind") or "reasoning")
        if kind not in KINDS:
            raise ChannelError(f"unknown session kind: {kind}")
        connection, model, effort = self._new_choice(sender, new)
        spec: str | None = None
        workplace: Any = None
        spec_value = self._spec_of(new, kind)
        if spec_value is not None:
            info, workplace = spec_workplace(self._meta_dir, self._root, spec_value)
            title = clean_title(info.heading)
            spec = str(info.path)
        else:
            title = clean_title(new.get("title")) if "title" in new else title_of(text)
        try:
            # A worker is a normal session with the worker tag.
            summary = await self._manager.create(
                kind=kind,
                connection=connection,
                model=model,
                effort=effort,
                title=title,
                cwd=workplace,
                spec=spec,
            )
        except SessionError as exc:
            raise from_session_error(exc) from None
        except UnknownConnection as exc:
            raise ChannelError(str(exc)) from None
        logs.event(
            "channels",
            "target.created",
            level=logs.AI_SUPP,
            session=sender,
            target=summary.run_id,
            kind=kind,
        )
        return cast(str, summary.run_id)

    def _draft_payload(self, message: Message) -> dict[str, Any]:
        try:
            target = json.loads(message.target or "{}")
        except ValueError:
            target = {}
        return {
            "draft_id": message.draft_id,
            "message_id": message.id,
            "from": message.from_session,
            "from_title": self._title(message.from_session),
            "target": target,
            "text": message.text,
            "status": message.status,
            "created_at": message.created_at,
        }
