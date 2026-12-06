"""The owner's input on a held run's page, over real HTTP and headless Chromium: taps, text, keys, wheel, refusals."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import structlog
from playwright.async_api import Page
from test_screen_api import HeadlessChrome, browsing, finished, serving
from test_screen_api import chrome as chrome  # the fixture

from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import RUN_LIMITS, RunBrowser
from lekas.core.input import InputAccepted
from lekas.core.runs import RunEvent, StatusEvent
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.server.routes import RunStarted

pytestmark = pytest.mark.anyio

PAGE = (Path(__file__).parent / "fixtures" / "browser" / "touch.html").as_uri()
TYPED = "gizli-parola-12345"


def move(x: float, y: float) -> dict[str, object]:
    return {"kind": "move", "x": x, "y": y}


def press(kind: str, x: float, y: float, button: str = "left", clicks: int = 1) -> dict[str, object]:
    return {"kind": kind, "x": x, "y": y, "button": button, "clicks": clicks}


async def tab_of(browsers: RunBrowsers, run_id: str) -> Page:
    """The run's tab once the run has opened it."""
    async with asyncio.timeout(15):
        while (browser := browsers.get(run_id)) is None or browser.current_page() is None:
            await asyncio.sleep(0.05)
    page = browser.current_page()
    assert page is not None
    return page


async def centre(page: Page, selector: str) -> tuple[float, float]:
    """Where an element's middle is, as fractions of the viewport."""
    box = await page.locator(selector).bounding_box()
    size = page.viewport_size
    assert box is not None
    assert size is not None
    return (box["x"] + box["width"] / 2) / size["width"], (box["y"] + box["height"] / 2) / size["height"]


async def out(page: Page) -> str:
    return str(await page.locator("#out").text_content()).strip()  # pyright: ignore[reportAny] -- the Playwright text


async def test_taps_text_keys_and_wheel_reach_the_page_of_a_held_run(tmp_path: Path, chrome: HeadlessChrome) -> None:
    browsers, proceed = RunBrowsers(), asyncio.Event()
    app = create_app(tmp_path, browsing(chrome, browsers, PAGE, proceed), browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "bak"})).text)
        page = await tab_of(browsers, run.run_id)
        url = f"/runs/{run.run_id}/input"
        refused = await client.post(url, json={"events": [move(0.5, 0.5)]})  # not held yet
        await client.post(f"/runs/{run.run_id}/takeover")
        bx, by = await centre(page, "#tap")
        fx, fy = await centre(page, "#field")
        tapped = await client.post(url, json={"events": [move(bx, by), press("down", bx, by), press("up", bx, by)]})
        with structlog.testing.capture_logs() as logged:
            typed = await client.post(
                url,
                json={"events": [press("down", fx, fy), press("up", fx, fy), {"kind": "text", "text": TYPED}]},
            )
        await client.post(url, json={"events": [{"kind": "key", "key": "Enter"}]})
        await client.post(url, json={"events": [{"kind": "key", "key": "Shift+Tab"}]})
        focused = await page.evaluate("document.activeElement.id")  # pyright: ignore[reportAny] -- a JS string
        await client.post(url, json={"events": [{"kind": "wheel", "x": 0.5, "y": 0.5, "dx": 0, "dy": 400}]})
        await client.post(url, json={"events": [press("down", bx, by, "right"), press("up", bx, by, "right")]})
        double = [
            press("down", bx, by),
            press("up", bx, by),
            press("down", bx, by, clicks=2),
            press("up", bx, by, clicks=2),
        ]
        await client.post(url, json={"events": double})
        scrolled = await page.evaluate("scrollY")  # pyright: ignore[reportAny] -- a JS number
        written = await out(page)
        proceed.set()
    assert refused.status_code == 409
    assert InputAccepted.model_validate_json(tapped.text) == InputAccepted(accepted=3, url=PAGE, width=1280, height=720)
    assert typed.json()["accepted"] == 3
    assert f"tap enter:{TYPED}" in written
    assert focused == "tap"  # Shift+Tab from the field went back to the button
    assert scrolled == 400
    assert "context" in written
    assert "double" in written
    assert TYPED not in str(logged)  # nothing typed is logged
    assert [entry["events"] for entry in logged if entry["event"] == "owner_input"] == [3]


async def test_input_is_refused_unless_the_run_is_held_and_has_a_tab_and_the_events_are_valid(
    tmp_path: Path, chrome: HeadlessChrome
) -> None:
    browsers, proceed = RunBrowsers(), asyncio.Event()

    async def tabless(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        browsers.add(run_id, RunBrowser(chrome, RUN_LIMITS))
        yield StatusEvent(kind="status", text="Düşünüyor")
        await proceed.wait()
        yield finished()

    runner: Runner = tabless
    app = create_app(tmp_path, runner, browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "bak"})).text)
        url = f"/runs/{run.run_id}/input"
        await asyncio.sleep(0.2)
        await client.post(f"/runs/{run.run_id}/takeover")
        no_tab = await client.post(url, json={"events": [move(0.5, 0.5)]})
        none = await client.post(url, json={"events": []})
        bad_key = await client.post(url, json={"events": [{"kind": "key", "key": "Hyper+a"}]})
        unknown = await client.post("/runs/nope/input", json={"events": [move(0.5, 0.5)]})
        proceed.set()
    assert (no_tab.status_code, none.status_code, bad_key.status_code, unknown.status_code) == (409, 422, 422, 404)
    assert "no tab" in no_tab.text
