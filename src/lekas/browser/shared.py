"""The one Chrome LEKAS keeps for all runs, and each run's own tabs in it.

Chrome starts on the first browser call of any run (most runs never browse) and stays up for the next ones, so only
the first call pays its start. Each run gets its own BrowserSession, made on its first browser call and closed with the
run: it closes only the tabs that run opened.
"""

import asyncio
from pathlib import Path

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from lekas.browser.act import StepLimits
from lekas.browser.chrome import launch_chrome
from lekas.browser.hold import HoldGate
from lekas.browser.screen import Screen
from lekas.browser.session import BrowserSession, Limits
from lekas.core.runs import handback_note

RUN_LIMITS = Limits(
    outline_chars=6000,
    snapshot_ms=3000,
    partial_depth=4,
    load_ms=1500,
    steps=StepLimits(action_ms=2000, settle_ms=300),
    read_chars=4000,
)


class SharedChrome:
    """The owner's Chrome on LEKAS's own profile, started once on demand."""

    def __init__(self, profile: Path) -> None:
        self._profile = profile
        self._lock = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None

    async def context(self) -> BrowserContext:
        """The running browser context; starts Chrome when it is not running."""
        async with self._lock:
            if self._context is None:  # never started, or the owner quit Chrome (its close event forgets it)
                await self._stop()
                self._profile.mkdir(parents=True, exist_ok=True)
                self._playwright = await async_playwright().start()
                self._context = await launch_chrome(self._playwright, self._profile)
                self._context.on("close", lambda _: self._forget())
            return self._context

    def _forget(self) -> None:
        self._context = None

    async def _stop(self) -> None:
        if self._playwright is not None:
            await self._playwright.stop()
        self._playwright = None

    async def close(self) -> None:
        """Close Chrome and the Playwright driver."""
        async with self._lock:
            if self._context is not None:
                await self._context.close()
            self._context = None
            await self._stop()


class RunBrowser:
    """One run's browser session, made on the run's first browser call, and the live screen of its current tab."""

    def __init__(self, chrome: SharedChrome, limits: Limits) -> None:
        self._chrome = chrome
        self._limits = limits
        self._session: BrowserSession | None = None
        self.screen = Screen()
        self.gate = HoldGate()

    async def session(self) -> BrowserSession:
        """The run's session (a SessionSource for browser_tools)."""
        if self._session is None:
            session = BrowserSession(await self._chrome.context(), self._limits)
            session.follow_current(self.screen.set_page)
            self._session = session
        return self._session

    def current_page(self) -> Page | None:
        """The run's current tab, or None when it has none."""
        return None if self._session is None else self._session.current_page()

    def current_url(self) -> str | None:
        """The URL of the run's current tab, or None when it has none."""
        page = self.current_page()
        return None if page is None else page.url

    def hold(self) -> bool:
        """The owner takes the browser over: the run's tools wait before their next action. False if already held."""
        held = self.gate.hold()
        if held:
            self.screen.set_held(held=True)
        return held

    def release(self) -> bool:
        """The owner hands the browser back, with the note for the model. False if it was not held."""
        released = self.gate.release(handback_note(self.current_url()))
        if released:
            self.screen.set_held(held=False)
        return released

    async def close(self) -> None:
        """Close the tabs this run opened and end its screen; Chrome stays up for the next run."""
        if self._session is not None:
            await self._session.close()
        await self.screen.close()
