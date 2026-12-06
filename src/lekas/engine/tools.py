"""LEKAS's own tools for one run, served to the engine by an in-process MCP server named ``lekas``.

Every run gets fresh tool state (its own browser tabs, its own desktop refs, its memory book stamped with its run id)
over the one shared Chrome, and everything it opened closes when the run ends, however it ends.
"""

import time
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from claude_agent_sdk import create_sdk_mcp_server

from lekas.browser.hold import gated
from lekas.browser.registry import RunBrowsers
from lekas.browser.shared import RUN_LIMITS, RunBrowser, SharedChrome
from lekas.browser.tools import browser_tools
from lekas.core.runs import RunEvent
from lekas.desktop.session import DesktopSession
from lekas.desktop.tools import desktop_tools
from lekas.engine.claude import engine_options, run_prompt
from lekas.engine.inbox import Inboxes
from lekas.memory.tools import MemoryBook, memory_tools

SERVER = "lekas"

type OpenMemory = Callable[[], AbstractAsyncContextManager[MemoryBook]]  # opens the memory store for one run


def tool_runner(
    chrome: SharedChrome, browsers: RunBrowsers, memory: OpenMemory, workdir: Path, model: str, inboxes: Inboxes
) -> Callable[[str, str], AsyncIterator[RunEvent]]:
    """A runner whose runs have LEKAS's tools next to Claude Code's, and read steering messages from `inboxes`."""

    async def run(run_id: str, prompt: str) -> AsyncIterator[RunEvent]:
        browser = RunBrowser(chrome, RUN_LIMITS)
        browsers.add(run_id, browser)
        try:
            async with memory() as book:
                tools = [
                    *(gated(tool, browser.gate) for tool in browser_tools(browser.session)),
                    *desktop_tools(DesktopSession()),
                    *memory_tools(book, run_id, time.time),
                ]
                server = create_sdk_mcp_server(SERVER, tools=tools)
                names = [f"mcp__{SERVER}__{tool.name}" for tool in tools]
                options = engine_options(workdir, model, {SERVER: server}, names)
                async for event in run_prompt(prompt, options, inboxes.inbox(run_id)):
                    yield event
        finally:
            browsers.remove(run_id)
            await browser.close()

    return run
