"""Runs that keep going when nobody watches: each run is a task that records its events; viewers replay and follow."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import structlog

from lekas.core.runs import (
    FinishedEvent,
    NumberedEvent,
    RunEvent,
    RunState,
    SteerDroppedEvent,
    state_after,
    stopped_event,
)
from lekas.engine.inbox import InboxClosed, Inboxes
from lekas.server.changes import ChangeSignal
from lekas.server.fanout import Subscription
from lekas.store.runs import RunStore

Runner = Callable[[str, str], AsyncIterator[RunEvent]]  # (run_id, prompt) -> the run's events
type StopHook = Callable[[str], Awaitable[None]]  # runs before a run is stopped, with its id

FOLLOWER_QUEUE_LIMIT = 1000  # live events one follower may hold unread before it is closed
REPLAY_PAGE_ROWS = 500  # stored events read at once while a follower catches up: a long run never loads whole

log = structlog.stdlib.get_logger()


@dataclass(frozen=True)
class Started:
    """The run an Idempotency-Key names, and whether this call started it (False: the key had started it before)."""

    run_id: str
    created: bool


class NotRunning(Exception):
    """A run was asked to stop or take a message but it is not running (it ended, or is not in this daemon)."""


class RunHub:
    """Starts runs, records every event, and fans live events out to whoever follows a run."""

    def __init__(
        self,
        store: RunStore,
        runner: Runner,
        follower_limit: int = FOLLOWER_QUEUE_LIMIT,
        inboxes: Inboxes | None = None,
    ) -> None:
        self._store = store
        self._runner = runner
        self._follower_limit = follower_limit
        self._inboxes = inboxes if inboxes is not None else Inboxes()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._stopping: set[str] = set()
        self._stop_hooks: list[StopHook] = []
        self._seqs: dict[str, int] = {}  # the place the next event of each running run takes
        self._locks: dict[str, asyncio.Lock] = {}  # one event at a time per run: its place and its record stay in order
        self._finished: set[str] = set()
        self._followers: dict[str, list[Subscription[NumberedEvent]]] = {}
        self.changes = ChangeSignal()  # signalled whenever a run's summary changes
        self._keyed_starts = asyncio.Lock()  # a duplicate key waits until the first start has launched its run

    async def start(self, prompt: str) -> str:
        """Start a run in the background and return its id at once."""
        return await self.start_with(prompt, prompt, [])

    async def start_with(self, prompt: str, model_prompt: str, first: list[RunEvent]) -> str:
        """Start a run that records the owner's `prompt` and the events `first` (the files the owner attached), but
        asks the model `model_prompt` (the prompt with those files' paths)."""
        run_id = uuid.uuid4().hex
        await self._store.create(run_id, prompt, time.time())
        self.changes.bump()
        await self._launch(run_id, model_prompt, first)
        return run_id

    async def start_once(self, key: str, prompt: str, model_prompt: str, first: list[RunEvent]) -> Started:
        """Like `start_with`, but the same `key` within 24 h starts nothing and names the run it started first."""
        async with self._keyed_starts:
            run_id = uuid.uuid4().hex
            named = await self._store.create_once(key, run_id, prompt, time.time())
            if named == run_id:
                self.changes.bump()
                await self._launch(run_id, model_prompt, first)
            return Started(run_id=named, created=named == run_id)

    async def _launch(self, run_id: str, model_prompt: str, first: list[RunEvent]) -> None:
        self._seqs[run_id], self._locks[run_id] = 0, asyncio.Lock()
        for event in first:
            await self._emit(run_id, event, None)  # no follower or engine yet: nothing else holds this run's place
        self._inboxes.inbox(run_id)  # made before the run's task starts, so a message typed at once finds it
        self._tasks[run_id] = asyncio.create_task(self._drive(run_id, model_prompt))

    async def stop(self, run_id: str) -> None:
        """Cancel a running run and return once its `stopped` end is recorded."""
        task = self._tasks.get(run_id)
        if task is None:
            message = f"run {run_id} is not running"
            raise NotRunning(message)
        if run_id not in self._stopping:
            for hook in self._stop_hooks:
                await hook(run_id)
            self._stopping.add(run_id)
            task.cancel()
        await asyncio.wait([task])

    def add_stop_hook(self, hook: StopHook) -> None:
        """Run `hook` with the run's id before any run is stopped (the owner's hold on a browser is released)."""
        self._stop_hooks.append(hook)

    async def record(self, run_id: str, event: RunEvent) -> None:
        """Record an event of a running run in its place among the engine's own; NotRunning once it ended."""
        lock = self._locks.get(run_id)
        if lock is None:
            message = f"run {run_id} is not running"
            raise NotRunning(message)
        async with lock:
            if run_id not in self._tasks or run_id in self._stopping or run_id in self._finished:
                message = f"run {run_id} is not running"
                raise NotRunning(message)
            await self._emit(run_id, event, None)

    def steer(self, run_id: str, text: str) -> None:
        """Queue the owner's message for a running run; the agent takes it at its next step."""
        if run_id not in self._tasks or run_id in self._stopping:
            message = f"run {run_id} is not running"
            raise NotRunning(message)
        try:
            self._inboxes.inbox(run_id).put(text)
        except InboxClosed as error:
            message = f"run {run_id} is ending and takes no more messages"
            raise NotRunning(message) from error

    async def wait_ended(self, run_id: str) -> None:
        """Return once the run is no longer running (at once when it is not running now)."""
        task = self._tasks.get(run_id)
        if task is not None:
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
            self._finished.discard(run_id)
            self._seqs.pop(run_id, None)
            self._locks.pop(run_id, None)
            self._inboxes.discard(run_id)
            for follower in self._followers.get(run_id, []):
                follower.finish()  # a run that ended without its `finished` event must not leave followers waiting

    async def _pump(self, run_id: str, prompt: str) -> None:
        async for event in self._runner(run_id, prompt):
            async with self._locks[run_id]:
                if isinstance(event, FinishedEvent):
                    await self._drop_unread(run_id)
                await self._emit(run_id, event, state_after(event))
            if isinstance(event, FinishedEvent):
                return
        await self._end(run_id, _failure("the engine stopped without a result"), "failed")

    async def _end(self, run_id: str, event: FinishedEvent, state: RunState) -> None:
        """Record the end of a run, unless it already ended (a stop that came as the run finished)."""
        async with self._locks[run_id]:
            summary = await self._store.summary(run_id)
            if summary is not None and summary.state != "running":
                return
            await self._drop_unread(run_id)
            await self._emit(run_id, event, state)

    async def _emit(self, run_id: str, event: RunEvent, state: RunState | None) -> None:
        """Give an event the next place of its run and record it; the caller holds the run's lock."""
        numbered = NumberedEvent(seq=self._seqs[run_id], event=event)
        self._seqs[run_id] += 1
        if isinstance(event, FinishedEvent):
            self._finished.add(run_id)
        await self._record_whole(run_id, numbered, state)

    async def _drop_unread(self, run_id: str) -> None:
        """Close the run's inbox and record what the agent never took in, before the run's end; the caller holds
        the run's lock."""
        inbox = self._inboxes.inbox(run_id)
        inbox.close()
        for text in inbox.leftover():
            await self._emit(run_id, SteerDroppedEvent(kind="steer_dropped", text=text), None)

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
        if state is not None:
            self.changes.bump()
        for follower in self._followers.get(run_id, []):
            follower.offer(numbered)

    async def follow(self, run_id: str, after: int) -> AsyncIterator[NumberedEvent]:
        """Every event after `after`, once each: the recorded ones, then live ones until the run finishes.

        The follower subscribes, then captures the run's high-water mark (its newest seq), then replays the store in
        pages up to that mark. An event recorded after the capture is in the queue; one recorded before it is in the
        store, and possibly in the queue too: the seq check drops the repeat. The stream also ends, without a
        `finished` event, when the run's task ends without recording one, or when this follower fell behind: it
        resumes with the last seq it got.
        """
        follower: Subscription[NumberedEvent] = Subscription(self._follower_limit)
        self._followers.setdefault(run_id, []).append(follower)
        try:
            last = after
            async for numbered in self._replay(run_id, after):
                last = numbered.seq
                yield numbered
                if isinstance(numbered.event, FinishedEvent):
                    return
            while run_id in self._tasks or follower.has_unread():
                numbered = await follower.get()
                if numbered is None:
                    return
                if numbered.seq <= last:
                    continue
                last = numbered.seq
                yield numbered
                if isinstance(numbered.event, FinishedEvent):
                    return
        finally:
            self._unfollow(run_id, follower)

    async def _replay(self, run_id: str, after: int) -> AsyncIterator[NumberedEvent]:
        """The stored events after `after` up to the run's high-water mark captured now, one bounded page at a time."""
        high_water = await self._store.last_seq(run_id)
        last = after
        while last < high_water:
            page = await self._store.events(run_id, last, REPLAY_PAGE_ROWS)
            if not page:
                message = f"run {run_id} has no events after seq {last}, but its high-water mark was {high_water}"
                raise RuntimeError(message)
            for numbered in page:
                yield numbered
            last = page[-1].seq

    def _unfollow(self, run_id: str, follower: Subscription[NumberedEvent]) -> None:
        followers = self._followers[run_id]
        followers.remove(follower)
        if not followers:
            del self._followers[run_id]


def _failure(reason: str) -> FinishedEvent:
    return FinishedEvent(kind="finished", ok=False, answer=reason, turns=0, duration_ms=0, cost_usd=None, session_id="")
