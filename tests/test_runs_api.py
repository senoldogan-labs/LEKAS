"""Runs over the real API: start, follow as SSE, and survive a daemon restart.

The engine is replaced by a scripted runner here (the boundary fake AGENTS.md allows); the live engine run is in
test_engine.py.
"""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from pydantic import TypeAdapter

from lekas.core.runs import DeltaEvent, FinishedEvent, RunEvent, RunSummary, StatusEvent
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.server.routes import RunStarted

_SUMMARIES = TypeAdapter(list[RunSummary])


async def scripted(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield StatusEvent(kind="status", text="Düşünüyor")
    yield DeltaEvent(kind="delta", text=f"echo {prompt}")
    yield FinishedEvent(
        kind="finished", ok=True, answer=f"echo {prompt}", turns=1, duration_ms=5, cost_usd=None, session_id="s"
    )


async def run_and_read(home: Path, runner: Runner, prompt: str, after: int) -> tuple[str, str]:
    app = create_app(home, runner)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
            started = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": prompt})).text)
            stream = await client.get(f"/runs/{started.run_id}/events", params={"after": after})
            return started.run_id, stream.text


@pytest.mark.anyio
async def test_a_run_streams_its_events_as_numbered_sse_frames(tmp_path: Path) -> None:
    _, body = await run_and_read(tmp_path, scripted, "selam", -1)
    assert body.startswith("id: 0\nevent: status\ndata: ")
    assert "id: 1\nevent: delta\n" in body
    assert body.rstrip().splitlines()[-1].startswith('data: {"kind":"finished","ok":true')


@pytest.mark.anyio
async def test_runs_survive_a_daemon_restart(tmp_path: Path) -> None:
    run_id, _ = await run_and_read(tmp_path, scripted, "ilk", -1)
    app = create_app(tmp_path, scripted)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://lekas.test") as client:
            runs = _SUMMARIES.validate_json((await client.get("/runs")).text)
            replay = (await client.get(f"/runs/{run_id}/events")).text
            missing = await client.get("/runs/nope")
    assert [(r.run_id, r.prompt, r.state) for r in runs] == [(run_id, "ilk", "done")]
    assert "event: finished" in replay
    assert missing.status_code == 404


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
