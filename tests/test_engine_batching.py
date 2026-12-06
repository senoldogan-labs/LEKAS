"""The engine batches streamed text: a burst becomes few events through the real hub and store, and a pause flushes."""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import AssistantMessage, Message, ResultMessage, StreamEvent, ToolUseBlock

from lekas.core.runs import DeltaEvent, FinishedEvent, NumberedEvent, RunEvent, StatusEvent, ToolEvent
from lekas.engine.claude import run_events
from lekas.engine.inbox import Inbox
from lekas.server.hub import RunHub
from lekas.store.runs import RunStore


def piece(text: str) -> StreamEvent:
    event = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}
    return StreamEvent(uuid="u", session_id="s", event=event)


def result() -> ResultMessage:
    return ResultMessage(
        subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id="s", result="x"
    )


async def burst(count: int) -> AsyncIterator[Message]:
    for i in range(count):
        yield piece(f"w{i} ")
    yield AssistantMessage(content=[ToolUseBlock(id="t1", name="Read", input={})], model="claude-sonnet-5-5")
    yield piece("end")
    yield result()


@pytest.mark.anyio
async def test_a_burst_of_deltas_is_few_events_in_order_with_contiguous_seq(tmp_path: Path) -> None:
    async def runner(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        async for event in run_events(burst(1000), Inbox()):
            yield event

    async with RunStore(tmp_path / "lekas.sqlite3") as store:
        hub = RunHub(store, runner)
        run_id = await hub.start("x")
        seen: list[NumberedEvent] = [numbered async for numbered in hub.follow(run_id, -1)]
        stored = await store.events(run_id, -1, 10_000)
    assert seen == stored
    assert [n.seq for n in stored] == list(range(len(stored)))
    assert len(stored) < 60
    kinds = [n.event.kind for n in stored]
    assert kinds[0] == "status"
    assert kinds[-4:] == ["status", "tool", "delta", "finished"]  # the tool call flushed the text before it
    text = "".join(n.event.text for n in stored if isinstance(n.event, DeltaEvent))
    assert text == "".join(f"w{i} " for i in range(1000)) + "end"
    assert isinstance(stored[-1].event, FinishedEvent)
    assert isinstance(stored[-3].event, ToolEvent)
    assert isinstance(stored[-4].event, StatusEvent)


async def paused() -> AsyncIterator[Message]:
    yield piece("a")
    yield piece("b")
    yield piece("c")
    await asyncio.sleep(0.5)
    yield result()


@pytest.mark.anyio
async def test_text_waiting_goes_out_at_the_window_even_when_the_model_pauses() -> None:
    start = time.monotonic()
    arrivals: list[tuple[str, float]] = []
    async for event in run_events(paused(), Inbox()):
        if isinstance(event, DeltaEvent):
            arrivals.append((event.text, time.monotonic() - start))
    assert [text for text, _ in arrivals] == ["a", "bc"]
    assert arrivals[1][1] < 0.3  # long before the pause ended


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
