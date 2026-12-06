"""A real headless Chromium on a throwaway profile for each browser test, and the local HTML fixtures."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from lekas.browser.act import StepLimits
from lekas.browser.chrome import launch_headless, profile_dir
from lekas.browser.session import BrowserSession, Limits


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def limits() -> Limits:
    """Limits roomy enough for a slow CI runner."""
    return Limits(
        outline_chars=6000,
        snapshot_ms=5000,
        partial_depth=4,
        load_ms=1500,
        steps=StepLimits(action_ms=2000, settle_ms=300),
        read_chars=2000,
    )


@pytest.fixture
def pages() -> Path:
    """The folder of the local HTML fixtures."""
    return Path(__file__).parent.parent / "fixtures" / "browser"


@pytest.fixture
async def session(limits: Limits) -> AsyncIterator[BrowserSession]:
    """A browser session on headless Chromium; its tabs and the browser close after the test."""
    async with async_playwright() as playwright:
        context = await launch_headless(playwright, profile_dir())
        browser = BrowserSession(context, limits)
        yield browser
        await browser.close()
        await context.close()
