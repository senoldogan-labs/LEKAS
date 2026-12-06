"""Server-Sent Events framing of run events (parsed on the apps by LekasKit's ServerSentEventParser)."""

import asyncio
from collections.abc import AsyncGenerator

from pydantic import TypeAdapter

from lekas.core.runs import NumberedEvent, RunEvent, RunSummary

_EVENT = TypeAdapter[RunEvent](RunEvent)


def sse_frame(numbered: NumberedEvent) -> str:
    """One SSE frame: the place in the run as `id`, the event kind as `event`, the event as JSON `data`."""
    data = _EVENT.dump_json(numbered.event).decode()
    return f"id: {numbered.seq}\nevent: {numbered.event.kind}\ndata: {data}\n\n"


def change_frame(summary: RunSummary) -> str:
    """One SSE frame of the change feed: the revision as `id`, the run's newest summary as JSON `data`."""
    return f"id: {summary.revision}\nevent: run\ndata: {summary.model_dump_json()}\n\n"


HEARTBEAT_SECONDS = 15.0  # the apps count a stream silent for 35 s as dead
PING = ": ping\n\n"
HIGH_WATER_HEADER = "X-Lekas-High-Water"  # the newest seq of the run when the stream opened (-1: no events yet)
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}  # a reverse proxy must not buffer a stream


async def _next(frames: AsyncGenerator[str]) -> str | None:
    return await anext(frames, None)


async def with_heartbeat(frames: AsyncGenerator[str], interval: float) -> AsyncGenerator[str]:
    """The frames as they come, plus a `: ping` comment whenever `interval` seconds pass without one."""
    pending: asyncio.Task[str | None] | None = None
    try:
        while True:
            pending = asyncio.create_task(_next(frames))
            await asyncio.wait({pending}, timeout=interval)
            while not pending.done():
                yield PING
                await asyncio.wait({pending}, timeout=interval)
            frame = pending.result()
            if frame is None:
                return
            yield frame
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            await asyncio.wait({pending})
        await frames.aclose()
