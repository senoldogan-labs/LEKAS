"""A message source that goes silent: the line says so at 20, 45 and 90 s, and gives itself back when the step ends.

Time runs 500 times faster than the wall clock here (one real millisecond is two seconds of silence), so a three-minute
silence takes a few hundred milliseconds. The source is a scripted async generator of real SDK messages.
"""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    Message,
    ResultMessage,
    StreamEvent,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from lekas.core.runs import FinishedEvent, RunEvent, StatusEvent
from lekas.engine.claude import run_events
from lekas.engine.inbox import Inbox
from lekas.engine.silence import Clock, SilenceWatch

SPEED = 500.0
CLOCK = Clock(lambda: time.monotonic() * SPEED, SPEED)

pytestmark = pytest.mark.anyio


async def silent_for(seconds: float) -> None:
    await asyncio.sleep(seconds / SPEED)


def tool_call(tool_id: str, tool: str, tool_input: dict[str, object]) -> Message:
    return AssistantMessage(content=[ToolUseBlock(id=tool_id, name=tool, input=tool_input)], model="m")


def tool_answer(tool_id: str) -> Message:
    return UserMessage(content=[ToolResultBlock(tool_use_id=tool_id, content="ok", is_error=False)])


def result() -> Message:
    return ResultMessage(
        subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id="s", result="x"
    )


def watched(source: AsyncIterator[Message]) -> AsyncGenerator[RunEvent]:
    watch = SilenceWatch(CLOCK)
    return watch.events(run_events(watch.messages(source), Inbox()))


async def collect(source: AsyncIterator[Message]) -> list[RunEvent]:
    return [event async for event in watched(source)]


def lines(events: list[RunEvent]) -> list[tuple[str, str | None]]:
    return [(e.text, e.target) for e in events if isinstance(e, StatusEvent)]


async def slow_page_then_slow_model() -> AsyncIterator[Message]:
    yield tool_call("t1", "mcp__lekas__browser_open", {"url": "https://www.duunitori.fi/x?q=1"})
    await silent_for(130)
    yield tool_answer("t1")
    await silent_for(25)
    yield result()


async def test_a_silent_tool_is_named_with_its_site_and_the_model_wait_after_it_too() -> None:
    events = await collect(slow_page_then_slow_model())
    assert lines(events) == [
        ("Düşünüyor", None),  # the run's first line
        ("Sayfa açılıyor", "duunitori.fi"),
        ("Sayfanın yanıtı bekleniyor · 20 sn", "duunitori.fi"),
        ("Sayfanın yanıtı bekleniyor · 45 sn", "duunitori.fi"),
        ("Sayfanın yanıtı bekleniyor · 90 sn", "duunitori.fi"),
        ("Sayfa açılıyor", "duunitori.fi"),  # the answer came: the line the silence covered, then thinking
        ("Düşünüyor", None),
        ("Model yanıtı bekleniyor · 20 sn", None),
        ("Düşünüyor", None),
    ]
    assert isinstance(events[-1], FinishedEvent)


async def test_a_message_that_stands_for_no_event_still_counts_as_alive() -> None:
    async def streaming() -> AsyncIterator[Message]:
        for _ in range(8):
            await silent_for(10)
            yield StreamEvent(uuid="u", session_id="s", event={"type": "ping"})  # no run event, but alive
        yield result()

    events = await collect(streaming())
    assert lines(events) == [("Düşünüyor", None)]  # only the first line: no silence update


async def test_a_failing_source_raises_in_the_consumer_after_its_events() -> None:
    async def broken() -> AsyncIterator[Message]:
        yield tool_call("t1", "Bash", {})
        raise RuntimeError("the CLI died")

    with pytest.raises(RuntimeError, match="the CLI died"):
        await collect(broken())


async def test_stopping_the_consumer_stops_the_source_while_it_is_silent() -> None:
    stopped = asyncio.Event()

    async def forever() -> AsyncIterator[Message]:
        try:
            yield tool_call("t1", "Bash", {})
            await asyncio.sleep(60)
        finally:
            stopped.set()

    events = watched(forever())
    async for event in events:
        if isinstance(event, StatusEvent) and event.text.endswith("20 sn"):
            break
    await events.aclose()
    await asyncio.wait_for(stopped.wait(), timeout=2)
