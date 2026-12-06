"""Tell the owner when a step stays silent, without ever cutting or retrying it.

The run's events are read in a task of their own, so an event that does not come cannot stop the line from being
updated. The messages of the engine pass through `messages` first: any message, also one that stands for no run event
(a frame of a tool input being written), counts as alive and ends a silence update the moment it comes.
"""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from enum import Enum

from claude_agent_sdk import Message

from lekas.core.runs import RunEvent
from lekas.core.silence import SilenceTracker


@dataclass(frozen=True, slots=True)
class Clock:
    """The time a run's silence is measured in: ``now`` in seconds, and how many of them pass per real second."""

    now: Callable[[], float]
    speed: float


SYSTEM_CLOCK = Clock(time.monotonic, 1.0)


class _Mark(Enum):
    PULSE = "a message came from the engine"
    END = "the events are over (they ended, or failed: awaiting the pump's task says which)"


@dataclass(frozen=True, slots=True)
class _Passing:
    event: RunEvent


@dataclass(frozen=True, slots=True)
class _Due:
    event: RunEvent


type Item = _Mark | _Passing | _Due


class SilenceWatch:
    """One run's silence: wrap its message stream with ``messages`` and its event stream with ``events``."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._tracker = SilenceTracker(clock.now())
        self._queue: asyncio.Queue[Item] = asyncio.Queue()

    async def messages(self, source: AsyncIterator[Message]) -> AsyncIterator[Message]:
        """``source``'s messages unchanged; each one is a sign of life. Closing this closes ``source``."""
        try:
            async for message in source:
                self._queue.put_nowait(_Mark.PULSE)
                yield message
        finally:
            if isinstance(source, AsyncGenerator):
                await source.aclose()  # the SDK keeps its CLI up until it is closed

    async def _pump(self, source: AsyncIterator[RunEvent]) -> None:
        try:
            async for event in source:
                self._queue.put_nowait(_Passing(event))
        finally:
            self._queue.put_nowait(_Mark.END)

    async def events(self, source: AsyncIterator[RunEvent]) -> AsyncGenerator[RunEvent]:
        """``source``'s events, plus a status event whenever nothing has come for a while."""
        pump = asyncio.create_task(self._pump(source))
        try:
            while True:
                item = await self._next()
                if item is _Mark.END:
                    await pump  # raises what ended the source, if anything
                    return
                for event in self._passing(item):
                    yield event
        finally:
            pump.cancel()
            await asyncio.wait({pump})

    async def _next(self) -> Item:
        """The next queued item; when the silence outlasts the next step, the update that is due (as an event)."""
        while True:
            wait = self._tracker.seconds_until_due(self._clock.now()) / self._clock.speed
            try:
                async with asyncio.timeout(wait):
                    return await self._queue.get()
            except TimeoutError:
                due = self._tracker.due(self._clock.now())
                if due is not None:
                    return _Due(due)

    def _passing(self, item: Item) -> list[RunEvent]:
        if isinstance(item, _Due):
            return [item.event]
        restored = self._tracker.alive(self._clock.now())
        events = [item.event] if isinstance(item, _Passing) else []
        for event in events:
            self._tracker.seen(event)
        return [*([restored] if restored is not None else []), *events]
