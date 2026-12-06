"""Computer use as Claude Agent SDK tools."""

import asyncio
import base64
from typing import Literal

from claude_agent_sdk import SdkMcpTool, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from lekas.core.desktop import DesktopError, Rect, Window, picture_text
from lekas.core.desktop_act import AnyStep
from lekas.desktop import capture
from lekas.desktop.act import run_steps
from lekas.desktop.apps import apple_script, apps_text, bring_forward, open_in_background
from lekas.desktop.session import DesktopSession, snapshot_text, take_snapshot

type DesktopTool = SdkMcpTool[dict[str, JsonValue]]


class TextContent(BaseModel):
    """An MCP text block."""

    type: Literal["text"] = "text"
    text: str


class ImageContent(BaseModel):
    """An MCP image block: base64 data and its media type."""

    type: Literal["image"] = "image"
    data: str
    mimeType: str  # MCP wire name


class ToolResult(BaseModel):
    """What a tool hands back to Claude."""

    content: list[TextContent | ImageContent]


class ScreenshotInput(BaseModel):
    """What desktop_screenshot takes: an app's front window, or a region of the screen in points."""

    model_config = ConfigDict(extra="forbid")

    app: str | None = Field(default=None, description="App name; its front window. Default: the frontmost app.")
    x: float | None = Field(default=None, description="Region left in screen points (with y, width, height).")
    y: float | None = None
    width: float | None = None
    height: float | None = None
    max_edge: int = Field(default=1280, ge=200, le=2560, description="Longer image side in pixels.")


class SnapshotInput(BaseModel):
    """What desktop_snapshot takes."""

    model_config = ConfigDict(extra="forbid")

    app: str | None = Field(default=None, description="App name. Default: the app of the frontmost window.")
    max_lines: int = Field(
        default=300, ge=1, le=2000, description="Outline lines at most; a few are enough to re-check one value."
    )


def snapshot(session: DesktopSession, request: SnapshotInput) -> ToolResult:
    """The front window of an app as a compact outline with refs, kept in ``session`` for later steps."""
    session.last = take_snapshot(request.app, request.max_lines)
    return ToolResult(content=[TextContent(text=snapshot_text(session.last))])


class ActInput(BaseModel):
    """What desktop_act takes."""

    model_config = ConfigDict(extra="forbid")

    steps: list[AnyStep] = Field(min_length=1, max_length=20, description="Steps, done in order.")


class AppsInput(BaseModel):
    """What desktop_apps takes."""

    model_config = ConfigDict(extra="forbid")

    do: Literal["list", "open", "activate"] = Field(
        description="list: apps with windows; open: start in the background, no focus taken; activate: bring forward."
    )
    name: str | None = Field(default=None, description="App name or bundle id, for open and activate.")


class AppleScriptInput(BaseModel):
    """What apple_script takes."""

    model_config = ConfigDict(extra="forbid")

    script: str = Field(min_length=1, description="AppleScript source, run with osascript.")
    timeout_s: float = Field(default=30, gt=0, le=300)


def apps(request: AppsInput) -> ToolResult:
    """List apps with windows, or open or activate one and name its window."""
    if request.do == "list":
        return ToolResult(content=[TextContent(text=apps_text())])
    if not request.name:
        raise DesktopError(f"desktop_apps {request.do} needs a name")
    window = bring_forward(request.name) if request.do == "activate" else open_in_background(request.name)
    return ToolResult(content=[TextContent(text=f'{window.app} (pid {window.pid}) window "{window.title}" is open')])


def screenshot(request: ScreenshotInput) -> ToolResult:
    """A screenshot as an MCP image plus one line that maps its pixels to screen points."""
    x, y, width, height = request.x, request.y, request.width, request.height
    if x is not None and y is not None and width is not None and height is not None:
        area = Rect(x=x, y=y, width=width, height=height)
        jpeg, picture = capture.region_shot(area, request.max_edge)
        where = "screen region"
    else:
        window: Window = capture.front_window(request.app)
        jpeg, picture = capture.window_shot(window, request.max_edge)
        where = f'{window.app} window "{window.title}"'
    image = ImageContent(data=base64.b64encode(jpeg).decode(), mimeType="image/jpeg")
    return ToolResult(content=[image, TextContent(text=picture_text(where, picture))])


async def _screenshot(arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
    result = await asyncio.to_thread(screenshot, ScreenshotInput.model_validate(arguments))
    return result.model_dump(mode="json")


async def _apps(arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
    result = await asyncio.to_thread(apps, AppsInput.model_validate(arguments))
    return result.model_dump(mode="json")


async def _apple_script(arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
    request = AppleScriptInput.model_validate(arguments)
    output = await asyncio.to_thread(apple_script, request.script, request.timeout_s)
    return ToolResult(content=[TextContent(text=output or "(no output)")]).model_dump(mode="json")


def desktop_tools(session: DesktopSession) -> list[DesktopTool]:
    """LEKAS's computer-use tools for the in-process MCP server; ``session`` is the run's own."""

    async def _snapshot(arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
        result = await asyncio.to_thread(snapshot, session, SnapshotInput.model_validate(arguments))
        return result.model_dump(mode="json")

    async def _act(arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
        steps = ActInput.model_validate(arguments).steps
        text = await asyncio.to_thread(run_steps, session, steps)
        return ToolResult(content=[TextContent(text=text)]).model_dump(mode="json")

    return [
        SdkMcpTool(
            name="desktop_apps",
            description="List the apps that have windows, open an app in the background (the owner keeps focus), or "
            "bring one forward (only when a step needs the real pointer).",
            input_schema=AppsInput.model_json_schema(),
            handler=_apps,
        ),
        SdkMcpTool(
            name="desktop_apple_script",
            description="Run AppleScript with osascript and return its output; best for apps with a scripting "
            "dictionary (Mail, Notes, Finder, Music). Never quit TextEdit: its restore sheet can delete documents.",
            input_schema=AppleScriptInput.model_json_schema(),
            handler=_apple_script,
        ),
        SdkMcpTool(
            name="desktop_act",
            description="Do steps in the app of the last desktop_snapshot, by ref: press, set_value, type (text), keys "
            "(chord like cmd+s), click (screen point; moves the pointer). Each step reports what changed in the "
            "window, with the new refs, so no new snapshot is needed to go on. Example: "
            '{"steps": [{"do": "press", "ref": "e13"}, {"do": "type", "text": "hello"}]}.',
            input_schema=ActInput.model_json_schema(),
            handler=_act,
        ),
        SdkMcpTool(
            name="desktop_snapshot",
            description="Read an app's front window through Accessibility as a compact outline: one line per element, "
            "refs like [e3] on controls that steps can act on. Cheaper and more exact than a screenshot.",
            input_schema=SnapshotInput.model_json_schema(),
            handler=_snapshot,
            annotations=ToolAnnotations(readOnlyHint=True),
        ),
        SdkMcpTool(
            name="desktop_screenshot",
            description="Screenshot an app's front window (default: the frontmost app), also when covered, or a "
            "screen region, as a small JPEG plus a line mapping its pixels to screen points.",
            input_schema=ScreenshotInput.model_json_schema(),
            handler=_screenshot,
            annotations=ToolAnnotations(readOnlyHint=True),
        ),
    ]
