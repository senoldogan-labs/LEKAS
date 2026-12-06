"""The owner's hold on a run's browser: tools wait for it, running actions finish first, the model is told once."""

import asyncio
from pathlib import Path

import pytest
from pydantic import BaseModel

from lekas.browser.hold import HoldGate, gated
from lekas.browser.session import BrowserSession
from lekas.browser.tools import BrowserTool, browser_tools

pytestmark = pytest.mark.anyio

NOTE = "The owner used the page meanwhile; it is now at the form."


class Block(BaseModel):
    type: str
    text: str | None = None


class Answer(BaseModel):
    content: list[Block]


async def snapshot(tool: BrowserTool) -> Answer:
    return Answer.model_validate(await tool.handler({}))


def gated_tools(session: BrowserSession, gate: HoldGate) -> dict[str, BrowserTool]:
    async def source() -> BrowserSession:
        return session

    return {tool.name: gated(tool, gate) for tool in browser_tools(source)}


async def test_a_held_browser_makes_the_next_action_wait_and_the_model_is_told_once(
    session: BrowserSession, pages: Path
) -> None:
    gate = HoldGate()
    tools = gated_tools(session, gate)
    await session.open((pages / "form.html").as_uri(), None)
    free = await snapshot(tools["browser_snapshot"])
    assert gate.hold()
    assert not gate.hold()  # held already
    waiting = asyncio.create_task(snapshot(tools["browser_snapshot"]))
    await asyncio.sleep(0.3)
    assert not waiting.done()
    assert gate.release(NOTE)
    assert not gate.release(NOTE)  # not held any more
    after = await asyncio.wait_for(waiting, timeout=5)
    again = await snapshot(tools["browser_snapshot"])
    assert free.content[0].text is not None
    assert after.content[0].text == NOTE
    assert after.content[1:] == free.content  # the note comes first; the answer follows it
    assert again == free


async def test_an_action_that_is_running_when_the_owner_asks_finishes_first(session: BrowserSession) -> None:
    gate = HoldGate()
    finish = asyncio.Event()

    async def action() -> None:
        async with gate.action():
            await finish.wait()

    running = asyncio.create_task(action())
    await asyncio.sleep(0.1)
    gate.hold()
    idle = asyncio.create_task(gate.idle())
    await asyncio.sleep(0.3)
    assert not idle.done()
    finish.set()
    await asyncio.wait_for(asyncio.gather(running, idle), timeout=5)
    assert gate.held
