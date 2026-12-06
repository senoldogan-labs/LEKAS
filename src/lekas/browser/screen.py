"""A run's live screen: Chrome's screencast of the run's current tab, for as many readers as watch.

The screencast runs only while at least one reader watches. A reader holds at most the newest item, so a slow reader
never queues pictures, and it is sent at most ``1 / MIN_FRAME_GAP_SECONDS`` frames per second.
"""

import asyncio
import time
from collections import deque
from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass

from playwright.async_api import CDPSession, Page
from playwright.async_api import Error as PlaywrightError

from lekas.core.screen import (
    FRAME_MAX_EDGE,
    FRAME_QUALITY,
    CdpFrame,
    ScreenFrame,
    ScreenHeld,
    ScreenIdle,
    ScreenItem,
    ScreenReleased,
    frame_of,
    seconds_until_next_frame,
)

TITLE_TIMEOUT_SECONDS = 1.0  # a page whose main thread is blocked (an open dialog) keeps its last title
_CAST_PARAMS: dict[str, object] = {
    "format": "jpeg",
    "quality": FRAME_QUALITY,
    "maxWidth": FRAME_MAX_EDGE,
    "maxHeight": FRAME_MAX_EDGE,
}


async def _send(cdp: CDPSession, method: str, params: dict[str, object]) -> None:
    """A Chrome DevTools command whose answer the screen does not use (Playwright types the answer as untyped)."""
    await cdp.send(method, params)  # pyright: ignore[reportUnknownMemberType]


NOT_ATTACHED = "Not attached to an active page"  # Chrome's answer for a tab that was created a moment ago
ATTACH_TRIES = 40
ATTACH_WAIT_SECONDS = 0.05


async def _start_when_attached(cdp: CDPSession) -> None:
    """Start the screencast; a tab still being set up refuses, so ask again for up to two seconds."""
    for attempt in range(ATTACH_TRIES):
        try:
            await _send(cdp, "Page.startScreencast", _CAST_PARAMS)
        except PlaywrightError as error:
            if NOT_ATTACHED not in str(error) or attempt == ATTACH_TRIES - 1:
                raise
            await asyncio.sleep(ATTACH_WAIT_SECONDS)
        else:
            return


class ScreenError(RuntimeError):
    """Chrome refused or broke the screencast of a tab."""


class _Reader:
    """What one watcher has not read yet: every change of the hold, and the newest picture only."""

    def __init__(self) -> None:
        self._signals: deque[ScreenItem] = deque()
        self._newest: ScreenItem | None = None
        self._wake = asyncio.Event()
        self._closed = False

    def offer(self, item: ScreenItem) -> None:
        self._newest = item
        self._wake.set()

    def signal(self, item: ScreenItem) -> None:
        self._signals.append(item)
        self._wake.set()

    def close(self) -> None:
        self._closed = True
        self._wake.set()

    async def next(self) -> ScreenItem | None:
        """The oldest unread signal, else the newest unread picture; None once the screen is closed and all read."""
        while not self._signals and self._newest is None:
            if self._closed:
                return None
            self._wake.clear()
            await self._wake.wait()
        if self._signals:
            return self._signals.popleft()
        item, self._newest = self._newest, None
        return item

    def newest_or(self, item: ScreenItem) -> ScreenItem:
        """A newer item that arrived while `item` waited to be sent, else `item`."""
        newer, self._newest = self._newest, None
        return item if newer is None else newer


@dataclass(frozen=True, slots=True)
class _Cast:
    page: Page
    cdp: CDPSession


class Screen:
    """The screen of one run: follows the run's current tab and casts it while somebody watches."""

    def __init__(self) -> None:
        self._page: Page | None = None
        self._cast: _Cast | None = None
        self._latest: ScreenFrame | None = None
        self._title = ""
        self._title_task: asyncio.Task[None] | None = None
        self._readers: list[_Reader] = []
        self._changed = asyncio.Event()
        self._supervisor: asyncio.Task[None] | None = None
        self._failure: ScreenError | None = None
        self._held = False
        self._closed = False

    @property
    def casting(self) -> bool:
        """Whether Chrome is painting frames for this screen right now."""
        return self._cast is not None

    def set_page(self, page: Page | None) -> None:
        """The run's current tab changed (None: the run has none)."""
        if page is self._page:
            return
        self._page, self._latest, self._title = page, None, ""
        if page is None:
            self._offer(ScreenIdle())
        else:
            page.once("close", lambda _: self._page_closed(page))
        self._changed.set()

    def set_held(self, *, held: bool) -> None:
        """The owner took the run's browser over, or handed it back: every reader is told."""
        self._held = held
        signal = ScreenHeld(by="owner") if held else ScreenReleased(by="owner")
        for reader in self._readers:
            reader.signal(signal)

    def _page_closed(self, page: Page) -> None:
        if self._page is page:
            self.set_page(None)

    async def watch(self) -> AsyncGenerator[ScreenItem]:
        """The newest frame now and each one after it, or `idle` while the run has no tab; ends when the run's browser
        closes. Leaving the generator is how a reader stops watching."""
        reader = self._join()
        sent_at: float | None = None
        try:
            while (item := await reader.next()) is not None:
                delay = seconds_until_next_frame(sent_at, time.monotonic()) if isinstance(item, ScreenFrame) else 0.0
                if delay > 0:
                    await asyncio.sleep(delay)
                    item = reader.newest_or(item)
                yield item
                sent_at = time.monotonic()
            if self._failure is not None:
                raise self._failure
        finally:
            self._readers.remove(reader)
            self._changed.set()

    def _join(self) -> _Reader:
        reader = _Reader()
        if self._held:
            reader.signal(ScreenHeld(by="owner"))
        if self._closed:
            reader.close()
        elif self._latest is not None:
            reader.offer(self._latest)
        elif self._page is None:
            reader.offer(ScreenIdle())
        self._readers.append(reader)
        if self._supervisor is None and not self._closed:
            self._supervisor = asyncio.create_task(self._supervise())
        self._changed.set()
        return reader

    def _offer(self, item: ScreenItem) -> None:
        for reader in self._readers:
            reader.offer(item)

    async def close(self) -> None:
        """The run's browser is closing: stop the screencast and end every reader."""
        self._closed = True
        self._changed.set()
        if self._supervisor is not None:
            await self._supervisor
        for reader in self._readers:
            reader.close()

    async def _supervise(self) -> None:
        """Keep the screencast on the tab that should be cast: the current one while somebody watches, else none."""
        try:
            while not self._closed:
                await self._changed.wait()
                self._changed.clear()
                await self._reconcile()
        except PlaywrightError as error:
            self._failure = ScreenError(f"the screencast failed: {error}")
            self._failure.__cause__ = error
            self._closed = True
        await self._stop_cast()
        for reader in self._readers:
            reader.close()

    async def _reconcile(self) -> None:
        wanted = self._page if self._readers and not self._closed else None
        if self._cast is not None and self._cast.page is wanted:
            return
        await self._stop_cast()
        if wanted is not None:
            await self._start_cast(wanted)

    async def _start_cast(self, page: Page) -> None:
        try:
            cdp = await page.context.new_cdp_session(page)
            cast = _Cast(page, cdp)

            async def on_frame(params: Mapping[str, object]) -> None:
                await self._on_frame(cast, CdpFrame.model_validate(params))

            cdp.on("Page.screencastFrame", on_frame)
            self._cast = cast
            await self._fetch_title(page)  # so that the first frame already carries the page's title
            await _start_when_attached(cdp)
        except PlaywrightError:
            if not page.is_closed():
                raise
            self._cast = None  # the tab closed while the cast started: `close` already made the screen idle

    async def _stop_cast(self) -> None:
        cast, self._cast = self._cast, None
        if cast is None:
            return
        try:
            await _send(cast.cdp, "Page.stopScreencast", {})
            await cast.cdp.detach()
        except PlaywrightError:
            if not cast.page.is_closed():
                raise  # a closed tab took its screencast with it; any other failure is real

    async def _on_frame(self, cast: _Cast, cdp_frame: CdpFrame) -> None:
        try:  # Chrome sends the next frame only after this one is acknowledged
            await _send(cast.cdp, "Page.screencastFrameAck", {"sessionId": cdp_frame.session_id})
        except PlaywrightError:
            if not cast.page.is_closed():
                raise
            return
        if self._cast is not cast:
            return  # a late frame of a tab the screen already left
        self._latest = frame_of(cdp_frame, cast.page.url, self._title)
        self._offer(self._latest)
        self._refresh_title(cast.page)

    def _refresh_title(self, page: Page) -> None:
        if self._title_task is None or self._title_task.done():
            self._title_task = asyncio.create_task(self._fetch_title(page))

    async def _fetch_title(self, page: Page) -> None:
        try:
            title = await asyncio.wait_for(page.title(), TITLE_TIMEOUT_SECONDS)
        except TimeoutError:
            return
        except PlaywrightError:
            if not page.is_closed():
                raise
            return
        if page is self._page and title != self._title:
            self._title = title
            if self._latest is not None:
                self._latest = self._latest.model_copy(update={"title": title})
                self._offer(self._latest)
