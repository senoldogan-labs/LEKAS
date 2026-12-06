"""The owner's taps, scrolls and keys on a held run's page, dispatched through Playwright."""

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from pydantic import TypeAdapter

from lekas.core.input import DownEvent, InputEvent, KeyEvent, MoveEvent, TextEvent, UpEvent, WheelEvent, css_position

_SIZE = TypeAdapter(tuple[int, int])


class InputRejectedError(RuntimeError):
    """The browser refused one event of a batch. The message names the event, never what was typed."""


async def viewport(page: Page) -> tuple[int, int]:
    """The page's viewport in CSS pixels now: what a position in the picture is a fraction of."""
    return _SIZE.validate_json(str(await page.evaluate("JSON.stringify([innerWidth, innerHeight])")))  # pyright: ignore[reportAny] -- a JS string


async def dispatch(page: Page, events: list[InputEvent], size: tuple[int, int]) -> None:
    """Send each event to the page in order; stops at the first one the browser refuses."""
    for index, event in enumerate(events):
        try:
            await _send(page, event, size)
        except PlaywrightError as error:
            message = f"event {index} of {len(events)} ({event.kind}) was refused by the browser; {index} were sent"
            raise InputRejectedError(message) from error


async def _send(page: Page, event: InputEvent, size: tuple[int, int]) -> None:
    match event:
        case MoveEvent():
            await page.mouse.move(*css_position(event.x, event.y, *size))
        case DownEvent():
            await page.mouse.move(*css_position(event.x, event.y, *size))
            await page.mouse.down(button=event.button, click_count=event.clicks)
        case UpEvent():
            await page.mouse.move(*css_position(event.x, event.y, *size))
            await page.mouse.up(button=event.button, click_count=event.clicks)
        case WheelEvent():
            await page.mouse.move(*css_position(event.x, event.y, *size))
            await page.mouse.wheel(event.dx, event.dy)
        case KeyEvent():
            await page.keyboard.press(event.key)
        case TextEvent():
            await page.keyboard.insert_text(event.text)
