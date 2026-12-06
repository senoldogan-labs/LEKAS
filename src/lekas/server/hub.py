"""Runs that keep going when nobody watches: each run is a task that records its events; viewers replay and follow."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable

import structlog

from lekas.core.runs import FinishedEvent, NumberedEvent, RunEvent, state_after
from lekas.store.runs import RunStore

Runner = Callable[[str], AsyncIterator[RunEvent]]

log = structlog.stdlib.get_logger()


class RunHub:
    """Starts runs, records every event, and fans live events out to whoever follows a run."""

    def __init__(self, store: RunStore, runner: Runner) -> None:
        self._store = store
        self._runner = runner
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._followers: dict[str, list[asyncio.Queue[NumberedEvent]]] = {}

    async def start(self, prompt: str) -> str:
        """Start a run in the background and return its id at once."""
        run_id = uuid.uuid4().hex
        await self._store.create(run_id, prompt, time.time())
        self._tasks[run_id] = asyncio.create_task(self._drive(run_id, prompt))
        return run_id

    async def _drive(self, run_id: str, prompt: str) -> None:
        seq = 0
        try:
            async for event in self._runner(prompt):
                await self._record(run_id, NumberedEvent(seq=seq, event=event))
                seq += 1
                if isinstance(event, FinishedEvent):
                    return
            await self._record(run_id, NumberedEvent(seq=seq, event=_failure("the engine stopped without a result")))
        except Exception as error:
            log.exception("run_failed", run_id=run_id)
            await self._record(run_id, NumberedEvent(seq=seq, event=_failure(f"{type(error).__name__}: {error}")))
        finally:
            self._tasks.pop(run_id, None)

    async def _record(self, run_id: str, numbered: NumberedEvent) -> None:
        await self._store.append(run_id, numbered, state_after(numbered.event))
        for queue in self._followers.get(run_id, []):
            queue.put_nowait(numbered)

    async def follow(self, run_id: str, after: int) -> AsyncIterator[NumberedEvent]:
        """Every event after `after`: the recorded ones first, then live ones until the run finishes."""
        queue: asyncio.Queue[NumberedEvent] = asyncio.Queue()
        self._followers.setdefault(run_id, []).append(queue)
        try:
            last = after
            for numbered in await self._store.events(run_id, after):
                last = numbered.seq
                yield numbered
                if isinstance(numbered.event, FinishedEvent):
                    return
            while run_id in self._tasks or not queue.empty():
                numbered = await queue.get()
                if numbered.seq <= last:
                    continue
                last = numbered.seq
                yield numbered
                if isinstance(numbered.event, FinishedEvent):
                    return
        finally:
            self._followers[run_id].remove(queue)


def _failure(reason: str) -> FinishedEvent:
    return FinishedEvent(kind="finished", ok=False, answer=reason, turns=0, duration_ms=0, cost_usd=None, session_id="")
