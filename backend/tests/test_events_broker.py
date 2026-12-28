from __future__ import annotations

import asyncio
import json

from chassis.events.broker import EventsBroker


async def _first_data(broker: EventsBroker, count: int = 1) -> list[dict]:
    got: list[dict] = []
    async for chunk in broker.subscribe(lambda: False):
        if chunk.startswith("event:"):
            got.append(json.loads(chunk.split("data: ", 1)[1]))
            if len(got) == count:
                break
    return got


def test_subscribers_share_one_producer() -> None:
    calls = {"n": 0}

    def compute() -> dict:
        calls["n"] += 1
        return {"n": 1}

    broker = EventsBroker(compute, interval_s=0.05, wake_s=0.02)

    async def scenario() -> None:
        results = await asyncio.gather(*(_first_data(broker) for _ in range(5)))
        assert all(r == [{"n": 1}] for r in results)

    asyncio.run(scenario())
    # five clients, one computation per tick (a handful of ticks at most, not five times that)
    assert 1 <= calls["n"] <= 3
    assert broker.stats()["subscribers"] == 0


def test_only_changes_are_sent_and_producer_stops_without_subscribers() -> None:
    state = {"v": 0}

    def compute() -> dict:
        return {"v": state["v"]}

    broker = EventsBroker(compute, interval_s=0.02, wake_s=0.01)

    async def scenario() -> None:
        async def bump() -> None:
            await asyncio.sleep(0.15)
            state["v"] = 1

        task = asyncio.create_task(bump())
        got = await _first_data(broker, 2)
        await task
        assert got == [{"v": 0}, {"v": 1}]  # no repeated {"v": 0} in between
        await asyncio.sleep(0.1)
        assert not broker.stats()["producer_running"]
        ticks = broker.ticks
        await asyncio.sleep(0.1)
        assert broker.ticks == ticks

    asyncio.run(scenario())
    assert broker.changes == 2


def test_stream_ends_when_the_server_stops() -> None:
    broker = EventsBroker(lambda: {}, interval_s=0.02, wake_s=0.01)
    stop = {"now": False}

    async def scenario() -> None:
        chunks = []
        async for chunk in broker.subscribe(lambda: stop["now"]):
            chunks.append(chunk)
            stop["now"] = True
        assert len(chunks) == 1

    asyncio.run(scenario())
