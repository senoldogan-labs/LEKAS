"""The run list's change feed: revisions in SQLite, restarts, the follower's seam, and GET /changes on a real server."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from test_sync_http import gated, serving

from lekas.core.runs import FinishedEvent, NumberedEvent, RunEvent, RunSummary
from lekas.server.app import create_app
from lekas.server.changes import follow_changes
from lekas.server.hub import RunHub
from lekas.server.routes import Live, RunStarted, runs_router
from lekas.store.attachments import AttachmentStore
from lekas.store.runs import RunStore

pytestmark = pytest.mark.anyio
_SEQS = TypeAdapter(list[tuple[int]])

OLD_SCHEMA = """
CREATE TABLE runs (run_id TEXT PRIMARY KEY, prompt TEXT NOT NULL, started_at REAL NOT NULL, state TEXT NOT NULL);
CREATE TABLE run_events (run_id TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (run_id, seq));
"""


def finished() -> FinishedEvent:
    return FinishedEvent(kind="finished", ok=True, answer="b", turns=1, duration_ms=1, cost_usd=None, session_id="s")


async def quick(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield finished()


async def test_every_summary_change_takes_the_next_revision_and_the_feed_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    async with RunStore(path) as store:
        await store.create("a", "x", 1.0)
        await store.create("b", "y", 2.0)
        await store.append("a", NumberedEvent(seq=0, event=finished()), "done")
        first = await store.changes_after(0, 10)
    async with RunStore(path) as store:  # the daemon restarted: run b was still running and is now interrupted
        later = await store.changes_after(first[-1].revision, 10)
        everything = await store.changes_after(0, 10)
    assert [(s.run_id, s.revision, s.state) for s in first] == [("b", 2, "running"), ("a", 3, "done")]
    assert [(s.run_id, s.revision, s.state) for s in later] == [("b", 4, "interrupted")]
    assert [s.run_id for s in everything] == ["a", "b"]  # each run once, in the order of its newest change


async def test_runs_recorded_before_revisions_existed_get_one_each_oldest_first(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    with sqlite3.connect(path) as old:
        old.executescript(OLD_SCHEMA)
        old.executemany("INSERT INTO runs VALUES (?, 'p', ?, 'done')", [("late", 5.0), ("early", 3.0)])
    async with RunStore(path) as store:
        await store.create("new", "p", 9.0)
        feed = await store.changes_after(0, 10)
    assert [(s.run_id, s.revision) for s in feed] == [("early", 1), ("late", 2), ("new", 3)]


async def test_a_read_never_returns_a_row_the_store_has_not_committed(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    async with RunStore(path) as store:
        await store.create("a", "x", 1.0)
        write = asyncio.create_task(store.append("a", NumberedEvent(seq=0, event=finished()), "done"))
        await asyncio.sleep(0)  # the write has begun and is between its statements
        returned = [n.seq for n in await store.events("a", -1, 10)]
        with sqlite3.connect(path) as other:  # a second connection sees only what is committed
            committed = _SEQS.validate_python(other.execute("SELECT seq FROM run_events WHERE run_id = 'a'").fetchall())
        await write
    assert set(returned) <= {seq for (seq,) in committed}


class LandingStore(RunStore):
    """A real store whose next feed read returns what it read, but only after `land` has run."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.land: Callable[[], Awaitable[None]] | None = None

    async def changes_after(self, revision: int, limit: int) -> list[RunSummary]:
        page = await super().changes_after(revision, limit)
        if self.land is not None:
            land, self.land = self.land, None
            await land()
        return page


async def test_a_change_landing_right_after_the_feed_read_is_not_missed(tmp_path: Path) -> None:
    release = asyncio.Event()

    async def open_run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        await release.wait()  # the run stays open, so only its creation can wake the feed
        yield finished()

    async with LandingStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, open_run)

        async def land() -> None:
            await hub.start("geç geldi")

        store.land = land
        change = await asyncio.wait_for(anext(follow_changes(store, hub.changes, 0)), timeout=5)
        release.set()
        await hub.wait_ended(change.run_id)
    assert change.prompt == "geç geldi"


async def read_changes(lines: AsyncIterator[str], stop_at: int | None) -> list[RunSummary]:
    """The summaries of a feed's lines, in order, up to revision `stop_at`; the same iterator can be read on."""
    found: list[RunSummary] = []
    async for line in lines:
        if line.startswith("data: "):
            found.append(RunSummary.model_validate_json(line.removeprefix("data: ")))
            if found[-1].revision == stop_at:
                break
    return found


async def test_a_cut_feed_resumes_by_last_event_id_over_a_real_server(tmp_path: Path) -> None:
    proceed = asyncio.Event()
    held = gated(proceed)

    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        async for event in (quick if prompt == "A" else held)(run_id, prompt):
            yield event

    async with serving(create_app(tmp_path, runner)) as base, httpx.AsyncClient(base_url=base) as client:
        run_a = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "A"})).text)
        await client.get(f"/runs/{run_a.run_id}/events")  # returns when A has finished: A is at revision 2
        async with client.stream("GET", "/changes", params={"after": 0}) as first:
            headers, lines = first.headers, first.aiter_lines()
            a_done = await asyncio.wait_for(read_changes(lines, stop_at=2), timeout=5)
            await client.post("/runs", json={"prompt": "B"})
            b_started = await asyncio.wait_for(read_changes(lines, stop_at=3), timeout=5)
        async with client.stream("GET", "/changes", headers={"Last-Event-ID": "3"}) as second:
            reader = asyncio.create_task(read_changes(second.aiter_lines(), stop_at=4))
            proceed.set()  # B finishes while the resumed feed is live
            b_done = await asyncio.wait_for(reader, timeout=5)
        async with client.stream("GET", "/changes") as fresh:
            everything = await asyncio.wait_for(read_changes(fresh.aiter_lines(), stop_at=4), timeout=5)
    assert [(s.prompt, s.revision, s.state) for s in a_done + b_started] == [("A", 2, "done"), ("B", 3, "running")]
    assert [(s.prompt, s.revision, s.state) for s in b_done] == [("B", 4, "done")]
    assert [(s.prompt, s.revision) for s in everything] == [("A", 2), ("B", 4)]  # B once, with its newest summary
    assert headers["cache-control"] == "no-cache"
    assert headers["x-accel-buffering"] == "no"


async def test_a_quiet_feed_sends_a_ping_comment_each_interval(tmp_path: Path) -> None:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with RunStore(tmp_path / "lekas.sqlite3") as store:
            live.store, live.hub = store, RunHub(store, quick)
            yield

    live = Live(hub=None, store=None, heartbeat_seconds=0.05)
    app = FastAPI(lifespan=lifespan)
    app.include_router(runs_router(live, AttachmentStore(tmp_path / "attachments")))
    async with (
        serving(app) as base,
        httpx.AsyncClient(base_url=base) as client,
        client.stream("GET", "/changes") as stream,
    ):
        lines: list[str] = []
        async for line in stream.aiter_lines():
            lines.append(line)
            if lines.count(": ping") == 2:
                break
    assert lines == [": ping", "", ": ping"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
