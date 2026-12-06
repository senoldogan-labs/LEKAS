"""The run hub over a real SQLite store: runs record every event, followers replay and resume, crashes are recorded."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from lekas.core.runs import DeltaEvent, FinishedEvent, NumberedEvent, RunEvent, StatusEvent
from lekas.server.hub import RunHub, Runner
from lekas.store.runs import RunStore


async def scripted(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield StatusEvent(kind="status", text="Düşünüyor")
    yield DeltaEvent(kind="delta", text=prompt)
    yield FinishedEvent(kind="finished", ok=True, answer=prompt, turns=1, duration_ms=5, cost_usd=None, session_id="s")


async def silent(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield StatusEvent(kind="status", text=prompt)


async def broken(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
    yield StatusEvent(kind="status", text=prompt)
    message = "engine went away"
    raise ConnectionError(message)


async def follow_all(home: Path, runner: Runner, after: int) -> tuple[list[NumberedEvent], str]:
    async with RunStore(home / "lekas.sqlite3") as store:
        hub = RunHub(store, runner)
        run_id = await hub.start("selam")
        seen = [numbered async for numbered in hub.follow(run_id, after)]
        summary = await store.summary(run_id)
    assert summary is not None
    return seen, summary.state


@pytest.mark.anyio
async def test_a_follower_sees_every_event_in_order(tmp_path: Path) -> None:
    seen, state = await follow_all(tmp_path, scripted, -1)
    assert [n.seq for n in seen] == [0, 1, 2]
    assert seen[1].event == DeltaEvent(kind="delta", text="selam")
    assert state == "done"


@pytest.mark.anyio
async def test_a_follower_resumes_after_the_place_it_saw(tmp_path: Path) -> None:
    seen, _ = await follow_all(tmp_path, scripted, 1)
    assert [n.seq for n in seen] == [2]


@pytest.mark.anyio
async def test_a_crash_and_a_missing_result_both_end_the_run_as_failed(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    crashed, crashed_state = await follow_all(tmp_path / "a", broken, -1)
    stopped, stopped_state = await follow_all(tmp_path / "b", silent, -1)
    assert (crashed_state, stopped_state) == ("failed", "failed")
    assert isinstance(crashed[-1].event, FinishedEvent)
    assert crashed[-1].event.answer == "ConnectionError: engine went away"
    assert isinstance(stopped[-1].event, FinishedEvent)
    assert stopped[-1].event.answer == "the engine stopped without a result"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
