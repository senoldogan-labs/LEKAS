"""A long run replays in bounded pages up to its high-water mark, in order, while new events keep arriving."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from lekas.core.runs import DeltaEvent, FinishedEvent, NumberedEvent, RunEvent, StatusEvent
from lekas.server.app import create_app
from lekas.server.hub import REPLAY_PAGE_ROWS, RunHub, Runner
from lekas.server.routes import RunStarted
from lekas.server.sse import HIGH_WATER_HEADER
from lekas.store.runs import RunStore

BEFORE_RELEASE = 3000
AFTER_RELEASE = 2000


def finished() -> FinishedEvent:
    return FinishedEvent(
        kind="finished", ok=True, answer="bitti", turns=1, duration_ms=1, cost_usd=None, session_id="s"
    )


def long_run(release: asyncio.Event) -> Runner:
    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        for number in range(1, BEFORE_RELEASE):
            yield DeltaEvent(kind="delta", text=str(number))
        await release.wait()
        for number in range(BEFORE_RELEASE, BEFORE_RELEASE + AFTER_RELEASE - 1):
            yield DeltaEvent(kind="delta", text=str(number))
        yield finished()

    return runner


@pytest.mark.anyio
async def test_a_store_read_is_one_bounded_page_in_order(tmp_path: Path) -> None:
    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        await store.create("r1", "x", 0.0)
        for seq in range(700):
            await store.append("r1", NumberedEvent(seq=seq, event=DeltaEvent(kind="delta", text=str(seq))), None)
        page = await store.events("r1", 99, 500)
        newest = await store.last_seq("r1")
        none_yet = await store.last_seq("no-such-run")
    assert [n.seq for n in page] == list(range(100, 600))
    assert (newest, none_yet) == (699, -1)


@pytest.mark.anyio
async def test_a_5000_event_run_replays_in_order_once_each_while_new_events_arrive(tmp_path: Path) -> None:
    release = asyncio.Event()
    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, long_run(release), follower_limit=10_000)
        run_id = await hub.start("x")
        while await store.last_seq(run_id) < BEFORE_RELEASE - 1:
            await asyncio.sleep(0)
        seen: list[NumberedEvent] = []
        follower = hub.follow(run_id, -1)
        seen.append(await asyncio.wait_for(anext(follower), timeout=10))  # the replay has begun; its mark is 2999
        release.set()  # the run now records 2,000 more events while this follower replays and drains
        async for numbered in follower:
            seen.append(numbered)
            await asyncio.sleep(0)  # a slow reader: new events keep landing in its queue meanwhile
    assert [n.seq for n in seen] == list(range(BEFORE_RELEASE + AFTER_RELEASE))
    assert isinstance(seen[-1].event, FinishedEvent)
    assert BEFORE_RELEASE > 5 * REPLAY_PAGE_ROWS


@pytest.mark.anyio
async def test_the_stream_says_how_far_the_run_had_got_when_it_opened(tmp_path: Path) -> None:
    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        yield DeltaEvent(kind="delta", text="a")
        yield finished()

    app = create_app(tmp_path, runner)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
            started = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "x"})).text)
            await client.get(f"/runs/{started.run_id}/events")  # reads the run through
            url = f"/runs/{started.run_id}/events"
            replay = await client.get(url)
            caught_up = await client.get(url, params={"after": 2})
            resumed = await client.get(url, headers={"Last-Event-ID": "1"})
    assert replay.headers[HIGH_WATER_HEADER] == "2"
    assert caught_up.headers[HIGH_WATER_HEADER] == "2"
    assert caught_up.text == ""  # nothing was missed: the mark equals the cursor
    assert resumed.headers[HIGH_WATER_HEADER] == "2"
    assert resumed.text.startswith("id: 2\nevent: finished")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
