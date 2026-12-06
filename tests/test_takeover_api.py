"""The owner takes a run's browser over and hands it back, over a real uvicorn server and headless Chromium.

The runner is a script standing in for the engine: it calls the run's real browser tools, behind the real hold gate.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, TypeAdapter
from test_screen_api import HeadlessChrome, finished, read_events, serving
from test_screen_api import chrome as chrome  # the fixture

from lekas.browser.hold import gated
from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import RUN_LIMITS, RunBrowser
from lekas.browser.tools import BrowserTool, browser_tools
from lekas.core.runs import NumberedEvent, RunEvent, RunSummary, StatusEvent
from lekas.server.app import create_app
from lekas.server.hub import Runner
from lekas.server.routes import RunStarted
from lekas.server.takeover import HandedBack, TakenOver

pytestmark = pytest.mark.anyio

PAGE = (Path(__file__).parent / "fixtures" / "browser" / "screen.html").as_uri() + "?c=red&t=Kirmizi"
NOTE = f"The owner used the page meanwhile; it is now at {PAGE}."
_EVENT = TypeAdapter[RunEvent](RunEvent)


class _Block(BaseModel):
    type: str
    text: str | None = None


class _Answer(BaseModel):
    content: list[_Block]


async def first_text(tool: BrowserTool, args: dict[str, object]) -> str:
    """The first piece of text of a tool's answer."""
    answer = _Answer.model_validate(await tool.handler(args))
    return answer.content[0].text or ""


@dataclass
class Script:
    """What the test tells the scripted runner, and what the runner's browser tools answered."""

    opened: asyncio.Event = field(default_factory=asyncio.Event)
    go: asyncio.Event = field(default_factory=asyncio.Event)
    working: asyncio.Event = field(default_factory=asyncio.Event)  # the run is in the middle of a browser action
    finish_action: asyncio.Event = field(default_factory=asyncio.Event)
    answers: list[str] = field(default_factory=list)


def scripted_browsing(chrome: HeadlessChrome, browsers: RunBrowsers, script: Script) -> Runner:
    """Opens a page, waits for `go`, then reads the page twice, each time through the hold gate."""

    async def run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        browser = RunBrowser(chrome, RUN_LIMITS)
        browsers.add(run_id, browser)
        tools = {tool.name: tool for tool in (gated(tool, browser.gate) for tool in browser_tools(browser.session))}
        try:
            yield StatusEvent(kind="status", text="Tarayıcıda çalışıyor")
            await first_text(tools["browser_open"], {"url": PAGE})
            script.opened.set()
            await script.go.wait()
            async with browser.gate.action():  # a browser action that is still running when the owner asks
                script.working.set()
                await script.finish_action.wait()
            script.answers.append(await first_text(tools["browser_snapshot"], {}))
            script.answers.append(await first_text(tools["browser_snapshot"], {}))
            yield finished()
        finally:
            browsers.remove(run_id)
            await browser.close()

    return run


async def replay(client: httpx.AsyncClient, run_id: str) -> list[NumberedEvent]:
    """Every recorded event of a run, as the events stream replays it."""
    frames = (await client.get(f"/runs/{run_id}/events")).text.strip().split("\n\n")
    fields = [dict(line.split(": ", 1) for line in frame.splitlines()) for frame in frames]
    return [NumberedEvent(seq=int(one["id"]), event=_EVENT.validate_json(one["data"])) for one in fields]


async def start(client: httpx.AsyncClient, script: Script) -> str:
    run = RunStarted.model_validate_json((await client.post("/runs", json={"prompt": "bak"})).text)
    await asyncio.wait_for(script.opened.wait(), timeout=15)
    return run.run_id


async def state_of(client: httpx.AsyncClient, run_id: str) -> str:
    return RunSummary.model_validate_json((await client.get(f"/runs/{run_id}")).text).state


async def until_over(client: httpx.AsyncClient, run_id: str) -> None:
    async with asyncio.timeout(15):
        while await state_of(client, run_id) == "running":
            await asyncio.sleep(0.05)


def statuses(recorded: list[NumberedEvent]) -> list[str]:
    return [n.event.text for n in recorded if isinstance(n.event, StatusEvent)]


async def test_a_held_run_waits_and_the_model_is_told_after_handback(tmp_path: Path, chrome: HeadlessChrome) -> None:
    script, browsers = Script(), RunBrowsers()
    app = create_app(tmp_path, scripted_browsing(chrome, browsers, script), browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run_id = await start(client, script)
        async with client.stream("GET", f"/runs/{run_id}/screen") as screen:
            lines = screen.aiter_lines()
            script.go.set()
            await asyncio.wait_for(script.working.wait(), timeout=5)
            took = asyncio.create_task(client.post(f"/runs/{run_id}/takeover"))
            await asyncio.sleep(0.3)
            answered_early = took.done()  # the action in flight finishes first
            script.finish_action.set()
            took_response = await asyncio.wait_for(took, timeout=5)
            again = await client.post(f"/runs/{run_id}/takeover")
            await asyncio.sleep(0.5)
            waited = list(script.answers)  # the run's next browser call waits for the owner
            back = await client.post(f"/runs/{run_id}/handback")
            await until_over(client, run_id)
            seen = [name for name, _ in await asyncio.wait_for(read_events(lines, until=None), timeout=10)]
        back_again = await client.post(f"/runs/{run_id}/handback")
        recorded = await replay(client, run_id)
    assert not answered_early
    assert TakenOver.model_validate_json(took_response.text) == TakenOver(held=True, url=PAGE)
    assert again.text == took_response.text  # taking over twice holds once
    assert waited == []
    assert (
        HandedBack.model_validate_json(back.text)
        == HandedBack(held=False)
        == HandedBack.model_validate_json(back_again.text)
    )
    assert script.answers[0].startswith(NOTE)
    assert NOTE not in script.answers[1]  # the model is told once
    assert [n.seq for n in recorded] == list(range(len(recorded)))
    assert [n.event.kind for n in recorded] == ["status", "held", "status", "released", "status", "finished"]
    assert statuses(recorded) == ["Tarayıcıda çalışıyor", "Sen kullanıyorsun", "Düşünüyor"]
    assert [name for name in seen if name in {"held", "released"}] == ["held", "released"]


async def test_stopping_a_held_run_releases_the_hold_and_stops_it(tmp_path: Path, chrome: HeadlessChrome) -> None:
    script, browsers = Script(), RunBrowsers()
    script.finish_action.set()
    app = create_app(tmp_path, scripted_browsing(chrome, browsers, script), browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run_id = await start(client, script)
        await client.post(f"/runs/{run_id}/takeover")
        script.go.set()
        await asyncio.sleep(0.3)  # the run's next browser call waits for the owner
        stopped = await client.post(f"/runs/{run_id}/stop")
        recorded = await replay(client, run_id)
    assert RunSummary.model_validate_json(stopped.text).state == "stopped"
    assert [n.event.kind for n in recorded] == ["status", "held", "status", "released", "status", "finished"]
    assert script.answers == []


async def test_only_a_running_run_with_a_browser_can_be_taken_over(tmp_path: Path, chrome: HeadlessChrome) -> None:
    script, browsers = Script(), RunBrowsers()
    script.go.set()
    script.finish_action.set()
    app = create_app(tmp_path, scripted_browsing(chrome, browsers, script), browsers)
    async with app.router.lifespan_context(app), serving(app) as base, httpx.AsyncClient(base_url=base) as client:
        run_id = await start(client, script)
        await until_over(client, run_id)
        ended = await client.post(f"/runs/{run_id}/takeover")
        unknown = await client.post("/runs/nope/takeover")
        unknown_back = await client.post("/runs/nope/handback")
    assert (ended.status_code, unknown.status_code, unknown_back.status_code) == (409, 404, 404)
    assert "not running" in ended.text
