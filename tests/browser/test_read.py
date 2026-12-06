"""browser_read_text, browser_screenshot, browser_eval and browser_tabs against real pages in headless Chromium."""

import base64
from pathlib import Path

import pytest
from pydantic import BaseModel

from lekas.browser.session import BrowserSession
from lekas.browser.tools import BrowserTool, SessionSource, browser_tools
from lekas.core.act import Step


def given(session: BrowserSession) -> SessionSource:
    """The source of an already started session."""

    async def source() -> BrowserSession:
        return session

    return source


pytestmark = pytest.mark.anyio


class Content(BaseModel):
    type: str
    text: str | None = None
    data: str | None = None


class Result(BaseModel):
    content: list[Content]


async def call(session: BrowserSession, name: str, args: dict[str, object]) -> Content:
    tool: BrowserTool = next(t for t in browser_tools(given(session)) if t.name == name)
    return Result.model_validate(await tool.handler(args)).content[0]  # pyright: ignore[reportAny] -- SDK types it Any


async def test_read_text_reads_on_in_slices(session: BrowserSession, pages: Path) -> None:
    await session.open((pages / "heavy.html").as_uri(), None)
    first = await call(session, "browser_read_text", {})
    assert first.text is not None
    assert first.text.startswith("Feed\nCompose")
    assert first.text.endswith("more characters: read_text with start=2000")
    second = await call(session, "browser_read_text", {"start": 2000})
    assert second.text is not None
    assert second.text[:20] not in first.text


async def test_screenshot_is_a_jpeg(session: BrowserSession, pages: Path) -> None:
    await session.open((pages / "form.html").as_uri(), None)
    picture = await call(session, "browser_screenshot", {})
    assert picture.type == "image"
    assert picture.data is not None
    assert base64.b64decode(picture.data)[:3] == b"\xff\xd8\xff"


async def test_eval_answers_json_and_lists_the_requests_it_sent(session: BrowserSession, pages: Path) -> None:
    await session.open((pages / "form.html").as_uri(), None)
    answer = await call(session, "browser_eval", {"script": "() => [document.title, document.forms.length]"})
    assert answer.text == '["Sign up", 1]'
    sent = await call(
        session, "browser_eval", {"script": "async () => { try { await fetch('http://127.0.0.1:9/x'); } catch {} }"}
    )
    assert sent.text is not None
    assert "Requests the script sent: GET http://127.0.0.1:9/x" in sent.text


async def test_a_popup_joins_the_run_and_can_be_closed(session: BrowserSession, pages: Path) -> None:
    view = await session.open((pages / "form.html").as_uri(), None)
    link = next(ln for ln in view.outline.splitlines() if "Open a copy" in ln)
    report = await session.act([Step(do="click", ref=link.rsplit("[", 1)[1].rstrip("]"))], None)
    assert ": ok, it opened a new tab" in report
    listed = await call(session, "browser_tabs", {"do": "list"})
    assert listed.text is not None
    assert listed.text.splitlines()[1].startswith("[t2] file://")
    closed = await call(session, "browser_tabs", {"do": "close", "tab": "t2"})
    assert closed.text == f"[t1]* {(pages / 'form.html').as_uri()}"
