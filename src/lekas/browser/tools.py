"""The browser tools as Claude Agent SDK tools, served to the engine by LEKAS's in-process MCP server.

Each tool validates its arguments with a pydantic model and answers in plain text written for few tokens.
"""

from collections.abc import Awaitable, Callable, Mapping

from claude_agent_sdk import SdkMcpTool
from pydantic import BaseModel

from lekas.browser.reading import read_text, run_script, screenshot_jpeg
from lekas.browser.session import BrowserSession
from lekas.core.act import ActInput
from lekas.core.browser import OpenInput, SnapshotInput, page_view_text
from lekas.core.reading import EvalInput, ReadTextInput, ScreenshotInput, TabsInput, WaitInput

type ToolArgs = Mapping[str, object]
type ToolResult = dict[str, object]
type BrowserTool = SdkMcpTool[ToolArgs]
type SessionSource = Callable[[], Awaitable[BrowserSession]]  # the run's session, made on the first browser call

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

READ_HELP = "The visible text of a tab or of one element (by ref), for reading articles, mails or tables."
SCREENSHOT_HELP = "A picture of the tab's view or of one element (by ref); use it when the outline is not enough."
EVAL_HELP = (
    "Run JavaScript in the page and get its result as JSON; requests it sends are listed. Prefer act and read_text."
)
TABS_HELP = "List this run's tabs (popups it opened included), switch to one, or close one."
WAIT_HELP = (
    "Wait for what the page does, then get what changed: the URL changes, an element (by ref) is gone, an element "
    "with an exact text appears, or the page goes quiet. Do not guess a thank-you text: wait for the form to be gone. "
    "A wait that is not met says what the page shows instead (an invalid field, an alert, a dialog)."
)


def text_result(text: str) -> ToolResult:
    """A tool's answer as MCP content."""
    return {"content": [{"type": "text", "text": text}]}


def image_result(jpeg_base64: str) -> ToolResult:
    """A picture as MCP content."""
    return {"content": [{"type": "image", "data": jpeg_base64, "mimeType": "image/jpeg"}]}


def make_tool[M: BaseModel](
    name: str, help_text: str, model: type[M], run: Callable[[M], Awaitable[ToolResult]]
) -> BrowserTool:
    """An SDK tool whose arguments are checked against ``model`` and whose answer is ``run``'s."""

    async def handler(args: ToolArgs) -> ToolResult:
        return await run(model.model_validate(dict(args)))

    return SdkMcpTool(name=name, description=help_text, input_schema=model.model_json_schema(), handler=handler)


def browser_tools(source: SessionSource) -> list[BrowserTool]:
    """Every browser tool bound to one run's browser session, which ``source`` gives (starting it when needed)."""
    return sorted([*_page_tools(source), *_reading_tools(source)], key=lambda tool: tool.name)


def _page_tools(source: SessionSource) -> list[BrowserTool]:
    """The tools that load a page, act on it or wait for it."""

    async def open_page(args: OpenInput) -> ToolResult:
        return text_result(page_view_text(await (await source()).open(args.url, args.tab)))

    async def snapshot(args: SnapshotInput) -> ToolResult:
        return text_result(page_view_text(await (await source()).view(args.tab)))

    async def act(args: ActInput) -> ToolResult:
        return text_result(await (await source()).act(args.steps, args.tab))

    async def wait(args: WaitInput) -> ToolResult:
        return text_result(await (await source()).wait_for(args))

    return [
        make_tool("browser_act", ACT_HELP, ActInput, act),
        make_tool("browser_open", OPEN_HELP, OpenInput, open_page),
        make_tool("browser_snapshot", SNAPSHOT_HELP, SnapshotInput, snapshot),
        make_tool("browser_wait_for", WAIT_HELP, WaitInput, wait),
    ]


def _reading_tools(source: SessionSource) -> list[BrowserTool]:
    """The tools that read a page, run a script in it, or handle the run's tabs."""

    async def read(args: ReadTextInput) -> ToolResult:
        session = await source()
        return text_result(await read_text(session.page(args.tab)[1], args.ref, args.start, session.read_chars))

    async def picture(args: ScreenshotInput) -> ToolResult:
        session = await source()
        return image_result(await screenshot_jpeg(session.page(args.tab)[1], args.ref))

    async def script(args: EvalInput) -> ToolResult:
        session = await source()
        return text_result(await run_script(session.page(args.tab)[1], args.script))

    async def tabs(args: TabsInput) -> ToolResult:
        session = await source()
        if args.do == "close":
            await session.close_tab(args.tab or "")
        elif args.do == "switch":
            session.page(args.tab or "")
        return text_result(session.tabs_text())

    return [
        make_tool("browser_eval", EVAL_HELP, EvalInput, script),
        make_tool("browser_read_text", READ_HELP, ReadTextInput, read),
        make_tool("browser_screenshot", SCREENSHOT_HELP, ScreenshotInput, picture),
        make_tool("browser_tabs", TABS_HELP, TabsInput, tabs),
    ]
