"""LEKAS's own tools for one run, served to the engine by an in-process MCP server named ``lekas``.

Every run gets fresh tool state (its own browser tabs, its own desktop refs) over the one shared Chrome, and its tabs
close when the run ends, however it ends.
"""

from collections.abc import AsyncIterator, Callable
from pathlib import Path

from claude_agent_sdk import create_sdk_mcp_server

from lekas.browser.shared import RUN_LIMITS, RunBrowser, SharedChrome
from lekas.browser.tools import browser_tools
from lekas.core.runs import RunEvent
from lekas.desktop.session import DesktopSession
from lekas.desktop.tools import desktop_tools
from lekas.engine.claude import engine_options, run_prompt

SERVER = "lekas"


def tool_runner(chrome: SharedChrome, workdir: Path, model: str) -> Callable[[str], AsyncIterator[RunEvent]]:
    """A runner whose runs have LEKAS's browser and computer-use tools next to Claude Code's built-in ones."""

    async def run(prompt: str) -> AsyncIterator[RunEvent]:
        browser = RunBrowser(chrome, RUN_LIMITS)
        tools = [*browser_tools(browser.session), *desktop_tools(DesktopSession())]
        server = create_sdk_mcp_server(SERVER, tools=tools)
        names = [f"mcp__{SERVER}__{tool.name}" for tool in tools]
        try:
            async for event in run_prompt(prompt, engine_options(workdir, model, {SERVER: server}, names)):
                yield event
        finally:
            await browser.close()

    return run
