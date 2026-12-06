"""Reading a page: its text, a picture of it, and the answer of a script, each sized for few tokens."""

import base64
import json

from playwright.async_api import Page, Request

from lekas.browser.act import element
from lekas.core.reading import requests_note, text_slice

_SCRIPT_RESULT_CHARS = 4000


async def read_text(page: Page, ref: str | None, start: int, size: int) -> str:
    """The visible text of the page or of one element, ``size`` characters from ``start``."""
    part = await element(page, ref) if ref is not None else page.locator("body")
    return text_slice(await part.inner_text(), start, size)


async def screenshot_jpeg(page: Page, ref: str | None) -> str:
    """A JPEG (quality 60) of the view or of one element, base64-encoded for MCP image content."""
    if ref is not None:
        data = await (await element(page, ref)).screenshot(type="jpeg", quality=60)
    else:
        data = await page.screenshot(type="jpeg", quality=60)
    return base64.b64encode(data).decode()


async def run_script(page: Page, script: str) -> str:
    """The script's result as JSON (cut when long), and every request the page sent while it ran."""
    sent: list[str] = []

    def note(request: Request) -> None:
        sent.append(f"{request.method} {request.url[:120]}")

    page.on("request", note)
    try:
        result: object = await page.evaluate(script)  # pyright: ignore[reportAny] -- JSON-like by Playwright's contract
    finally:
        page.remove_listener("request", note)
    text = json.dumps(result, ensure_ascii=False, default=str)
    return text_slice(text, 0, _SCRIPT_RESULT_CHARS) + requests_note(sent)
