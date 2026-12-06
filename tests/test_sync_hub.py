"""The replay/live seam of RunHub.follow over a real SQLite store: no gap, no duplicate, no follower left waiting."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import pytest

from lekas.core.runs import DeltaEvent, FinishedEvent, NumberedEvent, RunEvent, StatusEvent
from lekas.server.hub import RunHub
from lekas.store.runs import RunStore

Landing = Callable[[], Awaitable[None]]


class LandingStore(RunStore):
    """A real store that lets the run record more events while a follower's replay is being read."""

    def __init__(self, path: Path, land: Landing) -> None:
        super().__init__(path)
        self.land = land


class LandsAfterRead(LandingStore):
    """The replay is read first; events land after that read, so only the live queue can deliver them."""

    async def events(self, run_id: str, after: int, limit: int) -> list[NumberedEvent]:
        recorded = await super().events(run_id, after, limit)
        await self.land()
        return recorded


class LandsBeforeRead(LandingStore):
    """Events land after the follower subscribed but before the read, so the replay and the queue both hold them."""

    async def events(self, run_id: str, after: int, limit: int) -> list[NumberedEvent]:
        await self.land()
        return await super().events(run_id, after, limit)


def finished() -> FinishedEvent:
    return FinishedEvent(
        kind="finished", ok=True, answer="bitti", turns=1, duration_ms=1, cost_usd=None, session_id="s"
    )


@pytest.mark.anyio
@pytest.mark.parametrize("store_class", [LandsAfterRead, LandsBeforeRead])
async def test_events_landing_during_the_replay_arrive_exactly_once(
    tmp_path: Path, store_class: type[LandingStore]
) -> None:
    gate, landed = asyncio.Event(), asyncio.Event()

    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        await gate.wait()
        for number in range(1, 8):
            yield DeltaEvent(kind="delta", text=str(number))
        landed.set()
        yield finished()

    async def land() -> None:
        gate.set()
        await landed.wait()

    async with store_class(tmp_path / "lekas.sqlite3", land) as store:
        hub = RunHub(store, runner)
        run_id = await hub.start("selam")
        while await store.last_seq(run_id) < 0:
            await asyncio.sleep(0)  # the first event is stored, so the follower has a page to replay
        seen = await asyncio.wait_for(_collect(hub, run_id, -1), timeout=5)
    assert [n.seq for n in seen] == list(range(9))
    assert isinstance(seen[-1].event, FinishedEvent)


@pytest.mark.anyio
async def test_a_follower_that_falls_behind_is_closed_and_resumes_by_its_cursor(tmp_path: Path) -> None:
    go = asyncio.Event()

    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        await go.wait()
        for number in range(1, 20):
            yield DeltaEvent(kind="delta", text=str(number))
        yield finished()

    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, runner, follower_limit=5)
        run_id = await hub.start("selam")
        slow = hub.follow(run_id, -1)
        first = await asyncio.wait_for(anext(slow), timeout=5)
        go.set()
        await asyncio.wait_for(_collect(hub, run_id, -1), timeout=5)  # a prompt reader sees the run through
        rest = [numbered async for numbered in slow]  # the queue overflowed while this reader stood still
        resumed = await asyncio.wait_for(_collect(hub, run_id, first.seq), timeout=5)
    assert (first.seq, rest) == (0, [])
    assert [n.seq for n in resumed] == list(range(1, 21))


@pytest.mark.anyio
async def test_a_follower_of_a_run_that_ended_without_a_finished_event_is_released(tmp_path: Path) -> None:
    async def cut(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        await asyncio.sleep(0.05)
        raise asyncio.CancelledError  # what a daemon shutdown does to the run's task

    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, cut)
        run_id = await hub.start("selam")
        seen = await asyncio.wait_for(_collect(hub, run_id, -1), timeout=5)
        summary = await store.summary(run_id)
    assert [n.seq for n in seen] == [0]
    assert summary is not None
    assert summary.state == "running"


async def _collect(hub: RunHub, run_id: str, after: int) -> list[NumberedEvent]:
    return [numbered async for numbered in hub.follow(run_id, after)]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
