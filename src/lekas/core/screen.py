"""What a run's live screen sends to the apps: one picture of the run's tab at a time, or `idle` when it has none."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FRAME_QUALITY = 80  # JPEG quality of a screencast frame
FRAME_MAX_EDGE = 1280  # the longest side of a frame in pixels; Chrome scales a larger page down
MIN_FRAME_GAP_SECONDS = 0.1  # at most 10 frames per second to one reader


class ScreenFrame(BaseModel):
    """One picture of the tab. `width` and `height` are the page's viewport in CSS pixels when it was painted."""

    model_config = ConfigDict(frozen=True)
    url: str
    title: str
    width: int
    height: int
    jpeg: str  # base64


class ScreenIdle(BaseModel):
    """The run has no tab to show (yet, or any more)."""

    model_config = ConfigDict(frozen=True)


class ScreenHeld(BaseModel):
    """The owner took the run's browser over."""

    model_config = ConfigDict(frozen=True)
    by: Literal["owner"]


class ScreenReleased(BaseModel):
    """The owner handed the run's browser back."""

    model_config = ConfigDict(frozen=True)
    by: Literal["owner"]


type ScreenItem = ScreenFrame | ScreenIdle | ScreenHeld | ScreenReleased


class CdpFrameMetadata(BaseModel):
    """The part of a `Page.screencastFrame` event's metadata the screen uses."""

    device_width: float = Field(alias="deviceWidth")
    device_height: float = Field(alias="deviceHeight")


class CdpFrame(BaseModel):
    """A `Page.screencastFrame` event from Chrome: the picture and the id its acknowledgement must carry."""

    data: str
    session_id: int = Field(alias="sessionId")
    metadata: CdpFrameMetadata


def frame_of(cdp: CdpFrame, url: str, title: str) -> ScreenFrame:
    """The frame the apps get for a Chrome frame of the page at `url` titled `title`."""
    return ScreenFrame(
        url=url,
        title=title,
        width=round(cdp.metadata.device_width),
        height=round(cdp.metadata.device_height),
        jpeg=cdp.data,
    )


def seconds_until_next_frame(last_sent: float | None, now: float) -> float:
    """How long a reader that was sent a frame at `last_sent` waits before the next one (0 when none was sent)."""
    if last_sent is None:
        return 0.0
    return max(0.0, last_sent + MIN_FRAME_GAP_SECONDS - now)
