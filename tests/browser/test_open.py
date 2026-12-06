"""browser_open and browser_snapshot against real pages in headless Chromium."""

from dataclasses import replace
from pathlib import Path
from typing import Literal

import pytest
from playwright.async_api import async_playwright
from pydantic import BaseModel

from lekas.browser.chrome import launch_headless, profile_dir
from lekas.browser.session import BrowserSession, Limits, SnapshotTimeoutError, UnknownTabError
from lekas.browser.tools import BrowserTool, SessionSource, browser_tools


def given(session: BrowserSession) -> SessionSource:
    """The source of an already started session."""

    async def source() -> BrowserSession:
        return session

    return source


pytestmark = pytest.mark.anyio


async def call(tool: BrowserTool, args: dict[str, object]) -> str:
    result = await tool.handler(args)
    return TextResult.model_validate(result).content[0].text  # pyright: ignore[reportAny] -- the SDK types it Any


class TextContent(BaseModel):
    type: Literal["text"]
    text: str


class TextResult(BaseModel):
    content: list[TextContent]


async def test_open_returns_a_compact_outline_in_the_same_result(session: BrowserSession, pages: Path) -> None:
    tools = {tool.name: tool for tool in browser_tools(given(session))}
    text = await call(tools["browser_open"], {"url": (pages / "form.html").as_uri()})
    head, outline = text.split("\n", 1)
    assert head.startswith("[t1] Sign up | file://")
    assert 'h1 "Sign up"' in outline
    assert 'textbox "Name" [e' in outline
    assert 'options: "Red", "Blue"*' in outline
    assert 'button "Inside the frame" [f' in outline  # iframes are part of the outline
    assert "/url" not in outline
    assert '"|"' not in outline
    assert "generic" not in outline
    assert text == await call(tools["browser_snapshot"], {})


async def test_a_heavy_page_is_cut_to_the_budget_around_the_view(session: BrowserSession, pages: Path) -> None:
    view = await session.open((pages / "heavy.html").as_uri(), None)
    assert len(view.outline) <= 6000 + 200
    assert 'button "Compose"' in view.outline
    assert "lines outside the view or over the budget cut" in view.outline
    assert "Post 3999" not in view.outline


async def test_a_snapshot_that_cannot_finish_raises_with_the_url(pages: Path, limits: Limits) -> None:
    async with async_playwright() as playwright:
        context = await launch_headless(playwright, profile_dir())
        browser = BrowserSession(context, replace(limits, snapshot_ms=1))
        with pytest.raises(SnapshotTimeoutError, match=r"heavy\.html"):
            await browser.open((pages / "heavy.html").as_uri(), None)
        await context.close()


async def test_a_run_closes_only_its_own_tabs(pages: Path, limits: Limits) -> None:
    async with async_playwright() as playwright:
        context = await launch_headless(playwright, profile_dir())
        browser = BrowserSession(context, limits)
        view = await browser.open((pages / "form.html").as_uri(), None)
        owners_page = await context.new_page()
        await browser.close()
        assert not owners_page.is_closed()
        with pytest.raises(UnknownTabError):
            await browser.view(view.tab)
        await context.close()
