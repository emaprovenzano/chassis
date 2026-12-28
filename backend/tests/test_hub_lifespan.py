"""A project app's lifespan runs in a task of its own, and a failure surfaces."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI

from chassis.projects.hub import Hub, ProjectRuntime


def _runtime(lifespan: Any) -> ProjectRuntime:
    app = FastAPI(lifespan=lifespan)
    return ProjectRuntime(SimpleNamespace(id="p"), SimpleNamespace(), app)  # type: ignore[arg-type]


def test_a_lifespan_that_fails_raises_instead_of_hanging() -> None:
    @contextlib.asynccontextmanager
    async def broken(_app: Any):
        raise RuntimeError("boom")
        yield

    runtime = _runtime(broken)
    hub = Hub.__new__(Hub)

    async def start() -> None:
        await asyncio.wait_for(hub.ensure_started(runtime), timeout=2)

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(start())
    assert runtime.task is None


def test_a_lifespan_stays_open_until_the_hub_stops() -> None:
    events: list[str] = []

    @contextlib.asynccontextmanager
    async def tracked(_app: Any):
        events.append("start")
        yield
        events.append("stop")

    runtime = _runtime(tracked)
    hub = Hub.__new__(Hub)
    hub._runtimes = {"p": runtime}
    hub.catalog = SimpleNamespace(refresh_models_in_background=lambda: None)  # type: ignore[assignment]
    hub.updates = SimpleNamespace(start=lambda: None, stop=lambda: None)  # type: ignore[assignment]

    async def run() -> None:
        async with hub.lifespan():
            await hub.ensure_started(runtime)
            await hub.ensure_started(runtime)  # once only
            assert events == ["start"]
        assert events == ["start", "stop"]

    asyncio.run(run())


def test_the_hub_stops_the_session_engines_before_it_ends_the_apps() -> None:
    order: list[str] = []

    class Manager:
        async def shutdown(self) -> None:
            order.append("sessions")

    @contextlib.asynccontextmanager
    async def tracked(_app: Any):
        yield
        order.append("app")

    runtime = _runtime(tracked)
    runtime.app.state.session_manager = Manager()
    hub = Hub.__new__(Hub)
    hub._runtimes = {"p": runtime}
    hub.catalog = SimpleNamespace(refresh_models_in_background=lambda: None)  # type: ignore[assignment]
    hub.updates = SimpleNamespace(start=lambda: None, stop=lambda: None)  # type: ignore[assignment]

    async def run() -> None:
        async with hub.lifespan():
            await hub.ensure_started(runtime)

    asyncio.run(run())

    assert order == ["sessions", "app"]


def test_a_forgotten_project_leaves_no_agent_running() -> None:
    """A trust change, a move or a removal drops the runtime: its engines stop too."""
    stopped: list[str] = []

    class Manager:
        async def shutdown(self) -> None:
            stopped.append("sessions")

    @contextlib.asynccontextmanager
    async def tracked(_app: Any):
        yield

    runtime = _runtime(tracked)
    runtime.app.state.session_manager = Manager()
    hub = Hub.__new__(Hub)
    hub._runtimes = {"p": runtime}

    async def run() -> None:
        await hub.ensure_started(runtime)
        task = runtime.task
        hub.forget("p")
        await task

    asyncio.run(run())

    assert stopped == ["sessions"]
