"""The browser tools as Claude Agent SDK tools, served to the engine by LEKAS's in-process MCP server.

Each tool validates its arguments with a pydantic model and answers in plain text written for few tokens.
"""

from collections.abc import Awaitable, Callable, Mapping

from claude_agent_sdk import SdkMcpTool
from pydantic import BaseModel

from lekas.browser.session import BrowserSession
from lekas.core.act import ActInput
from lekas.core.browser import OpenInput, SnapshotInput, page_view_text

type ToolArgs = Mapping[str, object]
type ToolResult = dict[str, object]
type BrowserTool = SdkMcpTool[ToolArgs]

OPEN_HELP = (
    "Open a URL in a new tab (or the given tab) and return the page's outline in the same result: no snapshot call "
    "needed after it. Elements you can act on carry a ref like [e12]."
)
SNAPSHOT_HELP = (
    "The current outline of a tab. Only needed when the page changed by itself; act already reports what changed."
)

ACT_HELP = (
    "Run steps on a tab in one call (fill a whole form, then click Send): click, fill, type, press, select, check, "
    "uncheck, scroll, upload, each by ref. Answers how each step went (a click that changed nothing says so) and the "
    "lines of the outline that appeared (+) or went (-). The batch stops at the first failed step."
)


def text_result(text: str) -> ToolResult:
    """A tool's answer as MCP content."""
    return {"content": [{"type": "text", "text": text}]}


def make_tool[M: BaseModel](
    name: str, help_text: str, model: type[M], run: Callable[[M], Awaitable[str]]
) -> BrowserTool:
    """An SDK tool whose arguments are checked against ``model`` and whose answer is ``run``'s text."""

    async def handler(args: ToolArgs) -> ToolResult:
        return text_result(await run(model.model_validate(dict(args))))

    return SdkMcpTool(name=name, description=help_text, input_schema=model.model_json_schema(), handler=handler)


def browser_tools(session: BrowserSession) -> list[BrowserTool]:
    """Every browser tool bound to one run's browser session."""

    async def open_page(args: OpenInput) -> str:
        return page_view_text(await session.open(args.url, args.tab))

    async def snapshot(args: SnapshotInput) -> str:
        return page_view_text(await session.view(args.tab))

    async def act(args: ActInput) -> str:
        return await session.act(args.steps, args.tab)

    return [
        make_tool("browser_act", ACT_HELP, ActInput, act),
        make_tool("browser_open", OPEN_HELP, OpenInput, open_page),
        make_tool("browser_snapshot", SNAPSHOT_HELP, SnapshotInput, snapshot),
    ]
