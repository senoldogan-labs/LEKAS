"""Computer use as Claude Agent SDK tools."""

import asyncio
import base64
from typing import Literal

from claude_agent_sdk import SdkMcpTool, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from lekas.core.desktop import Rect, Window, picture_text
from lekas.desktop import capture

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


def desktop_tools() -> list[DesktopTool]:
    """LEKAS's computer-use tools for the in-process MCP server."""
    return [
        SdkMcpTool(
            name="desktop_screenshot",
            description="Screenshot an app's front window (default: the frontmost app), also when covered, or a "
            "screen region, as a small JPEG plus a line mapping its pixels to screen points.",
            input_schema=ScreenshotInput.model_json_schema(),
            handler=_screenshot,
            annotations=ToolAnnotations(readOnlyHint=True),
        ),
    ]
