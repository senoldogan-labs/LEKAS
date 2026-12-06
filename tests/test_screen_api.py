"""A run's live screen over a real uvicorn server: its tab as Server-Sent Events, ending with the run."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from playwright.async_api import BrowserContext, async_playwright
from pydantic import TypeAdapter

from lekas.browser.chrome import launch_headless, profile_dir
from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import RUN_LIMITS, RunBrowser, SharedChrome
from lekas.core.runs import FinishedEvent, RunEvent, StatusEvent
from lekas.core.screen import ScreenFrame
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.server.routes import RunStarted

pytestmark = pytest.mark.anyio

_ADDRESS = TypeAdapter(tuple[str, int])
_EVENT_NAME = "event: "
_DATA = "data: "


class HeadlessChrome(SharedChrome):
    """The shared Chrome on Playwright's headless Chromium (the owner's Chrome is the adapter boundary)."""

    def __init__(self, context: BrowserContext) -> None:
        super().__init__(profile_dir())
        self._headless = context

    async def context(self) -> BrowserContext:
        return self._headless


@asynccontextmanager
async def serving(app: FastAPI) -> AsyncGenerator[str]:
    """Run `app` on uvicorn at a free port on 127.0.0.1 and yield its base URL."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            await task
        await asyncio.sleep(0.01)
    _, port = _ADDRESS.validate_python(server.servers[0].sockets[0].getsockname())
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)


@pytest.fixture
async def chrome() -> AsyncIterator[HeadlessChrome]:
    async with async_playwright() as playwright:
        context = await launch_headless(playwright, profile_dir())
        yield HeadlessChrome(context)
        await context.close()


def finished() -> FinishedEvent:
    return FinishedEvent(
        kind="finished", ok=True, answer="bitti", turns=1, duration_ms=1, cost_usd=None, session_id="s"
    )


def browsing(chrome: SharedChrome, browsers: RunBrowsers, url: str, proceed: asyncio.Event) -> Runner:
    """What `tool_runner` does for a run's browser, without the engine: register it, open a page, close it."""

    async def run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        browser = RunBrowser(chrome, RUN_LIMITS)
        browsers.add(run_id, browser)
        try:
            yield StatusEvent(kind="status", text="Tarayıcıda çalışıyor")
            await (await browser.session()).open(url, None)
            await proceed.wait()
            yield finished()
        finally:
            browsers.remove(run_id)
            await browser.close()

    return run


def without_browser(proceed: asyncio.Event) -> Runner:
    async def run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        yield StatusEvent(kind="status", text="Düşünüyor")
        await proceed.wait()
        yield finished()

    return run


async def read_events(lines: AsyncIterator[str], until: str | None, containing: str = "") -> list[tuple[str, str]]:
    """The (event, data) pairs of a stream's lines, until an event named `until` with `containing` in its data."""
    events: list[tuple[str, str]] = []
    name = ""
    async for line in lines:
        if line.startswith(_EVENT_NAME):
            name = line.removeprefix(_EVENT_NAME)
        elif line.startswith(_DATA):
            events.append((name, line.removeprefix(_DATA)))
            if name == until and containing in events[-1][1]:
                break
    return events


async def test_a_run_with_a_tab_streams_frames_and_the_stream_ends_with_the_run(
    tmp_path: Path, chrome: HeadlessChrome
) -> None:
    proceed, browsers = asyncio.Event(), RunBrowsers()
    page = (Path(__file__).parent / "fixtures" / "browser" / "screen.html").as_uri() + "?c=red&t=Kirmizi"
    app = create_app(tmp_path, browsing(chrome, browsers, page, proceed), browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "bak"})).text)
        async with client.stream("GET", f"/runs/{run.run_id}/screen") as stream:
            lines = stream.aiter_lines()
            seen = await asyncio.wait_for(read_events(lines, until="frame", containing='"title":"Kirmizi"'), timeout=10)
            headers = stream.headers
            proceed.set()
            rest = await asyncio.wait_for(read_events(lines, until=None), timeout=10)  # the run ends: so does this
        unknown = await client.get("/runs/nope/screen")
    frame = ScreenFrame.model_validate_json(seen[-1][1])
    assert (frame.url, frame.title) == (page, "Kirmizi")
    assert rest[-1] == ("idle", "{}")  # the tab closed with the run
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache"
    assert unknown.status_code == 404


async def test_a_run_without_a_browser_streams_idle_and_the_stream_ends_with_the_run(tmp_path: Path) -> None:
    proceed = asyncio.Event()
    app = create_app(tmp_path, without_browser(proceed))
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "bak"})).text)
        async with client.stream("GET", f"/runs/{run.run_id}/screen") as stream:
            lines = stream.aiter_lines()
            seen = await asyncio.wait_for(read_events(lines, until="idle"), timeout=10)
            proceed.set()
            rest = await asyncio.wait_for(read_events(lines, until=None), timeout=10)
        after = await client.get(f"/runs/{run.run_id}/screen")  # a finished run: idle, then the end
    assert seen == [("idle", "{}")]
    assert rest == []
    assert after.text == "event: idle\ndata: {}\n\n"
