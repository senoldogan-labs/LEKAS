"""The live screen of a run: its browser tab as Server-Sent Events, frame by frame."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from lekas.browser.registry import RunBrowsers
from lekas.core.screen import ScreenFrame, ScreenHeld, ScreenIdle, ScreenItem, ScreenReleased
from lekas.server.routes import Live
from lekas.server.sse import SSE_HEADERS, with_heartbeat

IDLE_FRAME = "event: idle\ndata: {}\n\n"


def screen_sse(item: ScreenItem) -> str:
    """One SSE frame of the screen stream: `frame` with the picture, or `idle`."""
    match item:
        case ScreenFrame():
            return f"event: frame\ndata: {item.model_dump_json()}\n\n"
        case ScreenHeld():
            return f"event: held\ndata: {item.model_dump_json()}\n\n"
        case ScreenReleased():
            return f"event: released\ndata: {item.model_dump_json()}\n\n"
        case ScreenIdle():
            return IDLE_FRAME


async def _idle_for_good() -> AsyncGenerator[ScreenItem]:
    """The screen of a running run that has no browser: no tab, and none will come."""
    yield ScreenIdle()
    await asyncio.Event().wait()


async def _until_ended(items: AsyncIterator[ScreenItem], ended: asyncio.Task[None]) -> AsyncGenerator[str]:
    """The items as SSE frames until the run ends; `idle` is the last frame when it was not the last one sent."""
    pending = asyncio.ensure_future(anext(items, None))
    last: ScreenItem | None = None
    try:
        while True:
            await asyncio.wait({pending, ended}, return_when=asyncio.FIRST_COMPLETED)
            item = pending.result() if pending.done() else None
            if item is None:
                break
            last = item
            yield screen_sse(item)
            pending = asyncio.ensure_future(anext(items, None))
        if not isinstance(last, ScreenIdle):
            yield IDLE_FRAME
    finally:
        if not pending.done():
            pending.cancel()
            await asyncio.wait({pending})
        await _close(items)


async def _close(items: AsyncIterator[ScreenItem]) -> None:
    if isinstance(items, AsyncGenerator):
        await items.aclose()  # pyright: ignore[reportUnknownMemberType] -- the generator's own close


def screen_router(live: Live, browsers: RunBrowsers) -> APIRouter:
    """The /runs/{id}/screen endpoint over the daemon's live hub and the browsers of the running runs."""
    router = APIRouter()

    @router.get(
        "/runs/{run_id}/screen",
        operation_id="watchScreen",
        response_class=StreamingResponse,
        description=(
            "Server-Sent Events of the run's browser tab. `event: frame`, `data: {url, title, width, height, jpeg}`: "
            "a JPEG picture (base64) of the tab, where width and height are the page's viewport in CSS pixels when it "
            "was painted. `event: idle`, `data: {}`: the run has no tab (yet, or any more). `event: held` and "
            '`event: released`, `data: {"by": "owner"}`: the owner took the browser over or handed it back. A reader '
            "that falls behind is sent only the newest frame, and at most 10 frames arrive per second. The screen is "
            "cast only while somebody watches. A `: ping` comment arrives after every 15 s without an event. The "
            "stream ends when the run ends."
        ),
    )
    async def watch_screen(run_id: str) -> StreamingResponse:  # pyright: ignore[reportUnusedFunction] -- registered
        if await live.open_store().summary(run_id) is None:
            raise HTTPException(404, f"no run {run_id}")
        hub = live.running_hub()
        browser = browsers.get(run_id)
        items = _idle_for_good() if browser is None else browser.screen.watch()
        ended = asyncio.create_task(hub.wait_ended(run_id))
        frames = with_heartbeat(_until_ended(items, ended), live.heartbeat_seconds)
        return StreamingResponse(_cancelling(frames, ended), media_type="text/event-stream", headers=SSE_HEADERS)

    return router


async def _cancelling(frames: AsyncGenerator[str], ended: asyncio.Task[None]) -> AsyncGenerator[str]:
    """The frames; the wait for the run's end is cancelled when the reader leaves."""
    try:
        async for frame in frames:
            yield frame
    finally:
        ended.cancel()
        await asyncio.wait({ended})
