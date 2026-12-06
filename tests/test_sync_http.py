"""Run streams over a real uvicorn server and httpx streaming: cut connections resume with every event once."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from pydantic import TypeAdapter

from lekas.core.runs import DeltaEvent, FinishedEvent, RunEvent, StatusEvent
from lekas.server.app import create_app
from lekas.server.hub import RunHub, Runner
from lekas.server.routes import Live, RunStarted, runs_router
from lekas.store.attachments import AttachmentStore
from lekas.store.runs import RunStore

_ADDRESS = TypeAdapter(tuple[str, int])


def gated(proceed: asyncio.Event) -> Runner:
    """Three events, a wait for `proceed`, then three more and the end."""

    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="0")
        yield DeltaEvent(kind="delta", text="1")
        yield DeltaEvent(kind="delta", text="2")
        await proceed.wait()
        yield DeltaEvent(kind="delta", text="3")
        yield DeltaEvent(kind="delta", text="4")
        yield FinishedEvent(
            kind="finished", ok=True, answer="bitti", turns=1, duration_ms=1, cost_usd=None, session_id="s"
        )

    return runner


@asynccontextmanager
async def serving(app: FastAPI) -> AsyncGenerator[str]:
    """Run `app` on uvicorn at a free port on 127.0.0.1 and yield its base URL."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            await task
        await asyncio.sleep(0.01)
    _, port = _ADDRESS.validate_python(server.servers[0].sockets[0].getsockname())
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)


async def read_ids(response: httpx.Response, stop_at: int | None) -> list[int]:
    """The SSE ids of a stream, leaving it early (cutting the connection) once `stop_at` has arrived."""
    ids: list[int] = []
    async for line in response.aiter_lines():
        if line.startswith("id: "):
            ids.append(int(line.removeprefix("id: ")))
            if ids[-1] == stop_at:
                break
    return ids


@pytest.mark.anyio
async def test_a_cut_stream_resumes_by_last_event_id_with_every_event_once(tmp_path: Path) -> None:
    proceed = asyncio.Event()
    async with serving(create_app(tmp_path, gated(proceed))) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "selam"})).text)
        url = f"/runs/{run.run_id}/events"
        async with client.stream("GET", url) as first:
            headers = first.headers
            before_cut = await asyncio.wait_for(read_ids(first, stop_at=2), timeout=5)
        async with client.stream("GET", url, headers={"Last-Event-ID": "2"}) as second:
            reader = asyncio.create_task(read_ids(second, stop_at=None))
            proceed.set()  # the rest lands while the resumed stream is live
            after_cut = await asyncio.wait_for(reader, timeout=5)
        async with client.stream("GET", url) as replay:
            everything = await read_ids(replay, stop_at=None)
        async with client.stream("GET", url, params={"after": 0}, headers={"Last-Event-ID": "4"}) as header_wins:
            from_header = await read_ids(header_wins, stop_at=None)
        refused = await client.get(url, headers={"Last-Event-ID": "abc"})
    assert (before_cut, after_cut) == ([0, 1, 2], [3, 4, 5])
    assert everything == [0, 1, 2, 3, 4, 5]
    assert from_header == [5]  # the header wins over ?after=
    assert (refused.status_code, "Last-Event-ID" in refused.text) == (400, True)
    assert headers["cache-control"] == "no-cache"
    assert headers["x-accel-buffering"] == "no"
    assert headers["content-type"].startswith("text/event-stream")


@pytest.mark.anyio
async def test_a_quiet_stream_sends_a_ping_comment_each_interval(tmp_path: Path) -> None:
    proceed = asyncio.Event()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with RunStore(tmp_path / "lekas.sqlite3") as store:
            live.store, live.hub = store, RunHub(store, gated(proceed))
            yield

    live = Live(hub=None, store=None, heartbeat_seconds=0.05)
    app = FastAPI(lifespan=lifespan)
    app.include_router(runs_router(live, AttachmentStore(tmp_path / "attachments")))
    async with serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "selam"})).text)
        async with client.stream("GET", f"/runs/{run.run_id}/events") as stream:
            lines: list[str] = []
            async for line in stream.aiter_lines():
                lines.append(line)
                if lines.count(": ping") == 2:
                    proceed.set()  # after two pings the run goes on and ends the stream
    assert [line for line in lines if line.startswith("id: ")] == [f"id: {seq}" for seq in range(6)]
    assert lines.index(": ping") < lines.index("id: 3")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
