"""The change feed of the run list: which run summaries changed after a revision, then every change as it happens."""

import asyncio
from collections.abc import AsyncIterator

from lekas.core.runs import RunSummary
from lekas.store.runs import RunStore

CHANGE_PAGE_ROWS = 200  # summaries read at once while a follower catches up


class ChangeSignal:
    """Wakes the feed's followers when a run summary has changed. It carries no data: followers read the store."""

    def __init__(self) -> None:
        self._version = 0
        self._waiting: list[asyncio.Future[None]] = []

    @property
    def version(self) -> int:
        """How many times a change was signalled."""
        return self._version

    def bump(self) -> None:
        """A run summary changed and is in the store."""
        self._version += 1
        for waiter in self._waiting:
            if not waiter.done():
                waiter.set_result(None)
        self._waiting.clear()

    async def wait_after(self, seen: int) -> None:
        """Return once a change was signalled after version `seen` (at once when one already was)."""
        if self._version > seen:
            return
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting.append(waiter)
        try:
            await waiter
        finally:
            if waiter in self._waiting:
                self._waiting.remove(waiter)


async def follow_changes(store: RunStore, signal: ChangeSignal, after: int) -> AsyncIterator[RunSummary]:
    """Every run summary changed after revision `after`, oldest first, then each new change, forever.

    A run changed twice appears once, newest. The signal's version is taken before the store is read, so a change that
    lands after the read still wakes the follower; the store is the only source, so nothing repeats.
    """
    last = after
    while True:
        seen = signal.version
        page = await store.changes_after(last, CHANGE_PAGE_ROWS)
        if not page:
            await signal.wait_after(seen)
            continue
        for summary in page:
            yield summary
        last = page[-1].revision
