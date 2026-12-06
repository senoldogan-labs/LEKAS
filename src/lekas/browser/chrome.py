"""Starting the browser LEKAS drives: a persistent Chrome profile under ``$LEKAS_HOME/browser/profile``.

Every Chrome LEKAS starts gets ``--use-mock-keychain``: without it macOS can show the owner "Keychain Not Found" with a
button that resets their keychains. Tests start Playwright's headless Chromium on a throwaway profile the same way.
"""

import os
from pathlib import Path

from playwright.async_api import BrowserContext, Playwright

CHROME_ARGS = ("--use-mock-keychain", "--password-store=basic", "--no-first-run", "--no-default-browser-check")


def profile_dir() -> Path:
    """The browser profile folder of this LEKAS home; raises when ``LEKAS_HOME`` is not set."""
    home = os.environ.get("LEKAS_HOME")
    if not home:
        message = "LEKAS_HOME is not set; the browser profile lives under $LEKAS_HOME/browser/profile"
        raise RuntimeError(message)
    path = Path(home) / "browser" / "profile"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def launch_chrome(playwright: Playwright, profile: Path) -> BrowserContext:
    """The owner's installed Chrome, visible, on LEKAS's own profile."""
    return await playwright.chromium.launch_persistent_context(
        profile, channel="chrome", headless=False, args=list(CHROME_ARGS), no_viewport=True
    )


async def launch_headless(playwright: Playwright, profile: Path) -> BrowserContext:
    """Playwright's headless Chromium on the given profile: for tests, benchmarks and Linux CI."""
    return await playwright.chromium.launch_persistent_context(profile, headless=True, args=list(CHROME_ARGS))
