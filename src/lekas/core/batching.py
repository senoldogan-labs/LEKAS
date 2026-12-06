"""Merge a burst of streamed answer pieces into few run events. Pure: the caller passes the time, nothing is read.

The engine hears one text delta per few tokens. Each one used to become a stored row, a commit and an SSE frame. The
batcher lets the first text of a turn out at once, then at most one text event per window, or sooner once enough bytes
collect. Any event that is not text flushes the waiting text first, so the order of events never changes.
"""

from lekas.core.runs import DeltaEvent, RunEvent

TEXT_WINDOW_SECONDS = 0.05
TEXT_BATCH_BYTES = 2048


class TextBatcher:
    """Collects adjacent text deltas. The caller flushes at `due_at()` and when the stream ends."""

    def __init__(self, window_seconds: float, max_bytes: int) -> None:
        self._window = window_seconds
        self._max_bytes = max_bytes
        self._pieces: list[str] = []
        self._bytes = 0
        self._last_sent: float | None = None  # when text last left; None: the next text goes out at once

    def push(self, event: RunEvent, now: float) -> list[RunEvent]:
        """The events to emit now for one incoming event, in order."""
        if not isinstance(event, DeltaEvent):
            waiting = self.flush(now)
            self._last_sent = None  # the next text starts a new turn of text
            return [*waiting, event]
        self._pieces.append(event.text)
        self._bytes += len(event.text.encode())
        if self._last_sent is None or now - self._last_sent >= self._window or self._bytes >= self._max_bytes:
            return self.flush(now)
        return []

    def due_at(self) -> float | None:
        """When the waiting text must go out, or None when nothing waits."""
        if not self._pieces or self._last_sent is None:
            return None
        return self._last_sent + self._window

    def flush(self, now: float) -> list[RunEvent]:
        """The waiting text as one event (none when nothing waits)."""
        if not self._pieces:
            return []
        text = "".join(self._pieces)
        self._pieces = []
        self._bytes = 0
        self._last_sent = now
        return [DeltaEvent(kind="delta", text=text)]
