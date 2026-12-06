"""The owner's messages to a run that is working: a queue the engine reads, and a record of what it has taken in.

What the owner types while a run works is put here; the engine writes it to Claude Code, which takes it into the turn
under way (see `engine/claude.py`). What is still queued, or written but not taken in, when the run ends is `leftover`.
"""

import asyncio
import uuid
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from lekas.core.runs import SteeredEvent, SteerLedger


class InboxClosed(Exception):
    """A message was put to a run that no longer takes messages."""


@dataclass(frozen=True)
class Steer:
    """One message of the owner's, with the id the engine will report it back by."""

    message_id: str
    text: str


class Inbox:
    """One run's inbox. `put` is for the hub, `next` and `taken` for the engine, `close` and `leftover` for the end."""

    def __init__(self) -> None:
        self._queued: deque[str] = deque()
        self._ledger = SteerLedger()
        self._wake = asyncio.Event()
        self._closed = False

    def put(self, text: str) -> None:
        """Queue a message behind the earlier ones."""
        if self._closed:
            message = "the run no longer takes messages"
            raise InboxClosed(message)
        self._queued.append(text)
        self._wake.set()

    async def next(self) -> Steer | None:
        """The oldest queued message, written to the ledger as sent; waits for one; None once the inbox is closed."""
        while not self._queued and not self._closed:
            self._wake.clear()
            await self._wake.wait()
        if self._closed:
            return None
        steer = Steer(message_id=str(uuid.uuid4()), text=self._queued.popleft())
        self._ledger.sent(steer.message_id, steer.text)
        return steer

    def taken(self, message_ids: Sequence[str]) -> list[SteeredEvent]:
        """The engine took these messages in: a `steered` event for each one that was waiting."""
        return self._ledger.taken(message_ids)

    def awaiting_turn(self) -> bool:
        """Whether a message was written to the engine that no turn has taken in yet."""
        return bool(self._ledger.unsettled())

    def close(self) -> None:
        """Stop taking messages. Whatever is queued stays, for `leftover`."""
        self._closed = True
        self._wake.set()

    def leftover(self) -> list[str]:
        """The texts the engine never took in: written but not taken, then still queued, in the order typed."""
        return [*self._ledger.unsettled(), *self._queued]


class Inboxes:
    """The inbox of each run in this daemon, made on first use so hub and engine meet at the same one."""

    def __init__(self) -> None:
        self._by_run: dict[str, Inbox] = {}

    def inbox(self, run_id: str) -> Inbox:
        """The run's inbox, made if it has none yet."""
        return self._by_run.setdefault(run_id, Inbox())
