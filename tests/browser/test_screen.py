"""A run's live screen against real pages in headless Chromium: frames, changes, tab switches, slow readers."""

import asyncio
import base64
import time
from collections.abc import AsyncGenerator, AsyncIterator
from pathlib import Path

import pytest
from playwright.async_api import Page

from lekas.browser.screen import Screen
from lekas.browser.session import BrowserSession
from lekas.core.screen import ScreenFrame, ScreenIdle, ScreenItem

pytestmark = pytest.mark.anyio

WAIT_SECONDS = 10.0


@pytest.fixture
async def screen() -> AsyncIterator[Screen]:
    watched = Screen()
    yield watched
    await watched.close()


async def show(session: BrowserSession, screen: Screen, url: str) -> Page:
    """Open `url` in a new tab and point the screen at it."""
    await session.open(url, None)
    page = session.page(None)[1]
    screen.set_page(page)
    return page


def colour_page(pages: Path, colour: str, title: str) -> str:
    return f"{(pages / 'screen.html').as_uri()}?c={colour}&t={title}"


async def next_item(reader: AsyncGenerator[ScreenItem]) -> ScreenItem:
    return await asyncio.wait_for(anext(reader), timeout=WAIT_SECONDS)


async def frame_where(reader: AsyncGenerator[ScreenItem], title: str) -> ScreenFrame:
    """The first frame titled `title`; earlier frames of the same tab are skipped."""
    async with asyncio.timeout(WAIT_SECONDS):
        while True:
            item = await anext(reader)
            if isinstance(item, ScreenFrame) and item.title == title:
                return item


async def test_a_reader_sees_idle_then_the_tab_and_each_change_of_it(
    session: BrowserSession, screen: Screen, pages: Path
) -> None:
    reader = screen.watch()
    assert await next_item(reader) == ScreenIdle()  # the run has no tab yet
    url = colour_page(pages, "red", "Kirmizi")
    page = await show(session, screen, url)
    red = await frame_where(reader, "Kirmizi")
    await page.evaluate("paint('blue', 'Mavi')")
    blue = await frame_where(reader, "Mavi")
    await reader.aclose()
    assert (red.url, red.width, red.height) == (url, 1280, 720)
    assert base64.b64decode(red.jpeg)[:2] == b"\xff\xd8"  # a JPEG
    assert blue.jpeg != red.jpeg


async def test_a_slow_reader_is_sent_only_the_newest_frame(
    session: BrowserSession, screen: Screen, pages: Path
) -> None:
    page = await show(session, screen, colour_page(pages, "red", "Bir"))
    reader = screen.watch()
    await frame_where(reader, "Bir")
    for number in range(2, 7):  # the reader reads nothing while the page changes five times
        await page.evaluate(f"paint('rgb({number * 30}, 0, 0)', 'Adim {number}')")
        await asyncio.sleep(0.15)
    await asyncio.sleep(0.5)
    newest = await next_item(reader)
    assert isinstance(newest, ScreenFrame)
    assert newest.title == "Adim 6"
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(anext(reader), timeout=0.7)  # nothing older was queued behind it
    await reader.aclose()


async def test_a_reader_gets_at_most_ten_frames_a_second(session: BrowserSession, screen: Screen, pages: Path) -> None:
    page = await show(session, screen, colour_page(pages, "red", "Bir"))
    await page.evaluate("setInterval(() => paint('rgb(' + Math.floor(Math.random() * 255) + ',0,0)', 'Bir'), 5)")
    reader = screen.watch()
    await next_item(reader)
    started, frames = time.monotonic(), 0
    while time.monotonic() - started < 1.0:
        await next_item(reader)
        frames += 1
    await reader.aclose()
    assert 3 <= frames <= 11


async def test_chrome_paints_the_screencast_only_while_somebody_watches(
    session: BrowserSession, screen: Screen, pages: Path
) -> None:
    async def casting_stops() -> None:
        async with asyncio.timeout(WAIT_SECONDS):
            while screen.casting:
                await asyncio.sleep(0.02)

    await show(session, screen, colour_page(pages, "red", "Bir"))
    assert not screen.casting
    first, second = screen.watch(), screen.watch()
    await frame_where(first, "Bir")
    await frame_where(second, "Bir")
    assert screen.casting
    await first.aclose()
    await asyncio.sleep(0.2)
    assert screen.casting  # one reader still watches
    await second.aclose()
    await casting_stops()
    late = screen.watch()  # a reader that comes later starts it again and is shown the page at once
    assert (await frame_where(late, "Bir")).url.endswith("t=Bir")
    await late.aclose()
    screen.set_page(None)  # the run has no tab any more: a reader is told so
    last = screen.watch()
    assert await next_item(last) == ScreenIdle()
    await last.aclose()


async def test_the_screen_follows_the_tab_the_run_switches_to(
    session: BrowserSession, screen: Screen, pages: Path
) -> None:
    session.follow_current(screen.set_page)
    first, second = colour_page(pages, "red", "Bir"), colour_page(pages, "blue", "Iki")
    reader = screen.watch()
    assert await next_item(reader) == ScreenIdle()
    await session.open(first, None)
    await session.open(second, None)
    assert (await frame_where(reader, "Iki")).url == second
    session.page("t1")  # the model switches back to its first tab
    assert (await frame_where(reader, "Bir")).url == first
    await session.close_tab("t1")  # the tab the screen shows closes: the run is left on its other tab
    assert (await frame_where(reader, "Iki")).url == second
    await session.close_tab("t2")
    async with asyncio.timeout(WAIT_SECONDS):
        while await anext(reader) != ScreenIdle():
            pass
    await reader.aclose()
