"""Stopping a run and restarting the daemon over the real API; the engine is a scripted runner (the boundary fake)."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from lekas.core.runs import FinishedEvent, NumberedEvent, RunEvent, RunSummary, StatusEvent
from lekas.server.app import create_app
from lekas.server.routes import RunStarted
from lekas.store.runs import RunStore

BASE = "http://lekas.test"


def client_of(app: httpx.ASGITransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=app, base_url=BASE)


@pytest.mark.anyio
async def test_stopping_a_run_ends_it_for_followers_and_the_record(tmp_path: Path) -> None:
    started = asyncio.Event()

    async def endless(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text=prompt)
        started.set()
        await asyncio.Event().wait()

    app = create_app(tmp_path, endless)
    async with app.router.lifespan_context(app), client_of(httpx.ASGITransport(app=app)) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "uzun"})).text)
        follower = asyncio.create_task(client.get(f"/runs/{run.run_id}/events"))
        await asyncio.wait_for(started.wait(), timeout=5)
        stopped = await client.post(f"/runs/{run.run_id}/stop")
        followed = await asyncio.wait_for(follower, timeout=5)
        again = await client.post(f"/runs/{run.run_id}/stop")
        unknown = await client.post("/runs/nope/stop")
        replay = (await client.get(f"/runs/{run.run_id}/events")).text
    assert RunSummary.model_validate_json(stopped.text).state == "stopped"
    assert '"ok":false,"answer":"Durduruldu"' in followed.text
    assert followed.text == replay
    assert (again.status_code, unknown.status_code) == (409, 404)


@pytest.mark.anyio
async def test_a_run_left_running_by_a_dead_daemon_is_marked_interrupted_at_start(tmp_path: Path) -> None:
    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        await store.create("cut", "yarım", 1.0)
        await store.append("cut", NumberedEvent(seq=0, event=StatusEvent(kind="status", text="Düşünüyor")), None)

    async def unused(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text=prompt)

    app = create_app(tmp_path, unused)
    async with app.router.lifespan_context(app), client_of(httpx.ASGITransport(app=app)) as client:
        summary = RunSummary.model_validate_json((await client.get("/runs/cut")).text)
        events = (await client.get("/runs/cut/events")).text
        refused = await client.post("/runs/cut/stop")
    assert summary.state == "interrupted"
    assert events.count("event: finished") == 1
    assert "id: 1\nevent: finished" in events
    assert FinishedEvent.model_validate_json(events.rsplit("data: ", 1)[1]).ok is False
    assert refused.status_code == 409


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
