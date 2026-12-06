"""POST /runs/{id}/messages over the real app: messages queue, the agent takes them in, the rest is recorded.

The engine is a scripted runner that reads the run's inbox the way the real one does (engine/claude.py).
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from lekas.core.runs import FinishedEvent, RunEvent, StatusEvent
from lekas.engine.inbox import Inboxes
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.server.routes import RunStarted

FINISHED = FinishedEvent(kind="finished", ok=True, answer="ok", turns=1, duration_ms=5, cost_usd=None, session_id="s")


def taking(inboxes: Inboxes, count: int, gate: asyncio.Event) -> Runner:
    """A run that, once `gate` opens, takes in `count` of the owner's messages and finishes."""

    async def run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text=prompt)
        await gate.wait()
        inbox = inboxes.inbox(run_id)
        for _ in range(count):
            steer = await inbox.next()
            assert steer is not None
            for event in inbox.taken([steer.message_id]):
                yield event
        yield FINISHED

    return run


def frames(stream: str) -> list[tuple[str, str]]:
    """The (event kind, text) of each event in an SSE body; text is empty for kinds without any."""
    kinds = [line.removeprefix("event: ") for line in stream.splitlines() if line.startswith("event: ")]
    texts = [
        line.split('"text":"')[1].split('"')[0] if '"text":"' in line else ""
        for line in stream.splitlines()
        if line.startswith("data: ")
    ]
    return list(zip(kinds, texts, strict=True))


async def post(client: httpx.AsyncClient, run_id: str, text: str) -> httpx.Response:
    return await client.post(
        f"/runs/{run_id}/messages", json={"text": text}, headers={"Idempotency-Key": str(uuid.uuid4())}
    )


@pytest.mark.anyio
async def test_messages_queue_in_order_and_each_is_steered_when_the_agent_takes_it(tmp_path: Path) -> None:
    inboxes, gate = Inboxes(), asyncio.Event()
    app = create_app(tmp_path, taking(inboxes, 2, gate), inboxes=inboxes)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "uzun iş"})).text)
        first, second = await post(client, run.run_id, "bir"), await post(client, run.run_id, "iki")
        gate.set()
        stream = (await client.get(f"/runs/{run.run_id}/events")).text
        late = await post(client, run.run_id, "geç")
    assert (first.status_code, first.json(), second.status_code) == (202, {"accepted": True}, 202)
    assert [f for f in frames(stream) if f[0] == "steered"] == [("steered", "bir"), ("steered", "iki")]
    assert frames(stream)[-1][0] == "finished"
    assert late.status_code == 409


@pytest.mark.anyio
async def test_bad_requests_are_refused_without_queueing(tmp_path: Path) -> None:
    inboxes, gate = Inboxes(), asyncio.Event()
    app = create_app(tmp_path, taking(inboxes, 0, gate), inboxes=inboxes)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "x"})).text)
        empty = await post(client, run.run_id, "")
        long = await post(client, run.run_id, "a" * 8001)
        unknown = await post(client, "nope", "merhaba")
        gate.set()
        await client.get(f"/runs/{run.run_id}/events")  # the run ends before the app closes its store
    assert (empty.status_code, long.status_code, unknown.status_code) == (422, 422, 404)


@pytest.mark.anyio
async def test_messages_the_agent_never_took_in_are_recorded_before_the_end(tmp_path: Path) -> None:
    inboxes, gate = Inboxes(), asyncio.Event()
    started = asyncio.Event()

    async def endless(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text=prompt)
        started.set()
        await asyncio.Event().wait()

    app = create_app(tmp_path, taking(inboxes, 1, gate), inboxes=inboxes)
    other = create_app(tmp_path / "stopped", endless, inboxes=inboxes)
    (tmp_path / "stopped").mkdir()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "x"})).text)
        for text in ("a", "b", "c"):
            await post(client, run.run_id, text)
        gate.set()
        finished = frames((await client.get(f"/runs/{run.run_id}/events")).text)
    async with (
        other.router.lifespan_context(other),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=other), base_url="http://t") as client,
    ):
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "y"})).text)
        await asyncio.wait_for(started.wait(), timeout=5)
        await post(client, run.run_id, "durmadan önce")
        await client.post(f"/runs/{run.run_id}/stop")
        stopped = frames((await client.get(f"/runs/{run.run_id}/events")).text)
    assert finished[-4:] == [("steered", "a"), ("steer_dropped", "b"), ("steer_dropped", "c"), ("finished", "")]
    assert stopped[-2:] == [("steer_dropped", "durmadan önce"), ("finished", "")]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
