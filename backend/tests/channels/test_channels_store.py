"""The channels SQLite store: ordering, the pair index and the draft rows."""

from __future__ import annotations

from pathlib import Path

import pytest

from chassis.channels.repository import ChannelStore


@pytest.fixture()
def store(tmp_path: Path) -> ChannelStore:
    return ChannelStore(tmp_path / "channels.sqlite")


def test_one_channel_per_pair_and_a_closed_one_frees_the_pair(store: ChannelStore) -> None:
    channel = store.create_channel("ch-1", "A", "B", "A")
    assert channel.a == "A" and channel.b == "B"
    assert store.channel_between("B", "A") == channel
    store.set_channel_status("ch-1", "closed")
    assert store.channel_between("A", "B") is None
    second = store.create_channel("ch-2", "B", "A", "B")
    assert second.id == "ch-2"
    assert [item.id for item in store.list_channels()] == ["ch-2", "ch-1"]


def test_a_second_open_channel_for_the_same_pair_is_refused(store: ChannelStore) -> None:
    import sqlite3

    store.create_channel("ch-1", "A", "B", "A")
    with pytest.raises(sqlite3.IntegrityError):
        store.create_channel("ch-2", "A", "B", "A")


def test_pending_messages_are_ordered_by_priority_then_id(store: ChannelStore) -> None:
    channel = store.create_channel("ch-1", "A", "B", "A")
    first = store.add_message(
        channel_id=channel.id, from_session="A", to_session="B", text="one", status="pending"
    )
    second = store.add_message(
        channel_id=channel.id, from_session="A", to_session="B", text="two", status="pending"
    )
    assert store.next_pending("B").id == first.id
    store.update_message(second.id, priority=1)
    assert store.next_pending("B").id == second.id
    store.mark_delivered(second.id)
    assert store.next_pending("B").id == first.id
    assert store.pending_count("B") == 1


def test_a_draft_survives_and_is_confirmed_into_a_message(store: ChannelStore) -> None:
    draft = store.add_message(
        from_session="A",
        text="hello",
        status="draft",
        draft_id="cd-1",
        target='{"session": "B"}',
    )
    assert store.get_draft("cd-1") == draft
    assert store.pending_count("B") == 0
    channel = store.create_channel("ch-1", "A", "B", "A")
    confirmed = store.confirm_draft(draft.id, channel_id=channel.id, to_session="B", text="hello!")
    assert confirmed is not None
    assert confirmed.status == "pending"
    assert confirmed.channel_id == "ch-1"
    assert confirmed.text == "hello!"


def test_drop_pending_keeps_the_rows(store: ChannelStore) -> None:
    channel = store.create_channel("ch-1", "A", "B", "A")
    first = store.add_message(
        channel_id=channel.id, from_session="A", to_session="B", text="one", status="pending"
    )
    dropped = store.drop_pending(channel.id, "closed")
    assert [message.id for message in dropped] == [first.id]
    assert store.get_message(first.id).status == "dropped"
    assert store.pending_for_channel(channel.id) == []


def test_text_limits_are_enforced(store: ChannelStore) -> None:
    with pytest.raises(ValueError):
        store.add_message(from_session="A", text="", status="draft")
    with pytest.raises(ValueError):
        store.add_message(from_session="A", text="x" * 8001, status="draft")
