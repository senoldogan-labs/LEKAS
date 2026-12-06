"""Runs that keep going when nobody watches: each run is a task that records its events; viewers replay and follow."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable

import structlog

from lekas.core.runs import FinishedEvent, NumberedEvent, RunEvent, RunState, state_after, stopped_event
from lekas.store.runs import RunStore

Runner = Callable[[str, str], AsyncIterator[RunEvent]]  # (run_id, prompt) -> the run's events

log = structlog.stdlib.get_logger()


class NotRunning(Exception):
    """A run was asked to stop but it is not running (it ended, or there is no such run in this daemon)."""


class RunHub:
    """Starts runs, records every event, and fans live events out to whoever follows a run."""

    def __init__(self, store: RunStore, runner: Runner) -> None:
        self._store = store
        self._runner = runner
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._stopping: set[str] = set()
        self._followers: dict[str, list[asyncio.Queue[NumberedEvent]]] = {}

    async def start(self, prompt: str) -> str:
        """Start a run in the background and return its id at once."""
        run_id = uuid.uuid4().hex
        await self._store.create(run_id, prompt, time.time())
        self._tasks[run_id] = asyncio.create_task(self._drive(run_id, prompt))
        return run_id

    async def stop(self, run_id: str) -> None:
        """Cancel a running run and return once its `stopped` end is recorded."""
        task = self._tasks.get(run_id)
        if task is None:
            message = f"run {run_id} is not running"
            raise NotRunning(message)
        if run_id not in self._stopping:
            self._stopping.add(run_id)
            task.cancel()
        await asyncio.wait([task])

    async def _drive(self, run_id: str, prompt: str) -> None:
        try:
            await self._pump(run_id, prompt)
        except asyncio.CancelledError:
            if run_id not in self._stopping:
                raise  # the daemon is shutting down: the run stays `running` and the next start marks it interrupted
            await self._end(run_id, stopped_event(), "stopped")  # we asked for this cancellation, so it ends here
        except Exception as error:
            log.exception("run_failed", run_id=run_id)
            await self._end(run_id, _failure(f"{type(error).__name__}: {error}"), "failed")
        finally:
            self._tasks.pop(run_id, None)
            self._stopping.discard(run_id)

    async def _pump(self, run_id: str, prompt: str) -> None:
        seq = 0
        async for event in self._runner(run_id, prompt):
            await self._record_whole(run_id, NumberedEvent(seq=seq, event=event), state_after(event))
            seq += 1
            if isinstance(event, FinishedEvent):
                return
        await self._end(run_id, _failure("the engine stopped without a result"), "failed")

    async def _end(self, run_id: str, event: FinishedEvent, state: RunState) -> None:
        """Record the end of a run, unless it already ended (a stop that came as the run finished)."""
        summary = await self._store.summary(run_id)
        if summary is not None and summary.state != "running":
            return
        numbered = NumberedEvent(seq=await self._store.next_seq(run_id), event=event)
        await self._record(run_id, numbered, state)

    async def _record_whole(self, run_id: str, numbered: NumberedEvent, state: RunState | None) -> None:
        """Record an event even when a stop cancels the run meanwhile, so the store is never left half-written."""
        write = asyncio.ensure_future(self._record(run_id, numbered, state))
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            await write
            raise

    async def _record(self, run_id: str, numbered: NumberedEvent, state: RunState | None) -> None:
        await self._store.append(run_id, numbered, state)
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
