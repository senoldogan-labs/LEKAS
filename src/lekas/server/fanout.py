"""A bounded queue for one live follower of a stream, closed when it falls behind or the stream ends."""

import asyncio


class Subscription[T]:
    """What one follower reads live. It holds at most `limit` items; a follower that falls further behind is closed.

    Closing loses nothing: every item is in the store, and the follower resumes there by its cursor.
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._items: asyncio.Queue[T | None] = asyncio.Queue(maxsize=limit + 1)  # +1: the end marker always fits
        self._closed = False

    def offer(self, item: T) -> None:
        """Hand the follower a live item; close it instead when it already holds `limit` unread ones."""
        if self._closed:
            return
        if self._items.qsize() >= self._limit:
            self._drop_unread()
            self._end()
        else:
            self._items.put_nowait(item)

    def finish(self) -> None:
        """The stream is over: the follower reads what it holds, then `get` returns None."""
        if not self._closed:
            self._end()

    def has_unread(self) -> bool:
        """Whether `get` would answer without waiting."""
        return not self._items.empty()

    async def get(self) -> T | None:
        """The next live item, or None once the subscription is closed and read to its end."""
        return await self._items.get()

    def _drop_unread(self) -> None:
        while not self._items.empty():
            self._items.get_nowait()

    def _end(self) -> None:
        self._closed = True
        self._items.put_nowait(None)
