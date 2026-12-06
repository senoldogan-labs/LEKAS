"""Events the server records into a running run (the owner's hold) take their place among the engine's, in order."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from lekas.core.runs import FinishedEvent, RunEvent, StatusEvent, held_events, released_events
from lekas.server.hub import NotRunning, RunHub
from lekas.store.runs import RunStore

pytestmark = pytest.mark.anyio


async def test_recorded_events_sit_between_the_engines_with_no_gap_and_none_after_the_end(tmp_path: Path) -> None:
    middle = asyncio.Event()
    go_on = asyncio.Event()

    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="Tarayıcıda çalışıyor")
        middle.set()
        await go_on.wait()
        yield StatusEvent(kind="status", text="Yazıyor")
        yield FinishedEvent(kind="finished", ok=True, answer="b", turns=1, duration_ms=1, cost_usd=None, session_id="s")

    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, runner)
        run_id = await hub.start("bak")
        await middle.wait()
        for event in held_events():
            await hub.record(run_id, event)
        go_on.set()
        await hub.wait_ended(run_id)
        with pytest.raises(NotRunning, match=run_id):
            await hub.record(run_id, released_events()[0])
        recorded = await store.events(run_id, -1, 10_000)
    assert [n.seq for n in recorded] == [0, 1, 2, 3, 4]
    assert [n.event.kind for n in recorded] == ["status", "held", "status", "status", "finished"]
