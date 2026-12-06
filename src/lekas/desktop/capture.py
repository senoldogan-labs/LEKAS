"""Screenshots of one window or a screen region as a small JPEG: pixels from macOS's `screencapture` (ScreenCaptureKit
through PyObjC gave no image in an agent-started process), shrunk and encoded in-process by ImageIO."""

import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from lekas.core.desktop import DesktopError, Picture, Rect, Window, names_match
from lekas.desktop.macos import CFObject, appkit, quartz

SCREENCAPTURE = "/usr/sbin/screencapture"
ON_SCREEN_NO_DESKTOP = 1 | 16  # kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
JPEG_QUALITY = 0.6
CAPTURE_TIMEOUT_S = 10


def _window(row: Mapping[str, object]) -> Window | None:
    box = row.get("kCGWindowBounds")
    if row.get("kCGWindowLayer") != 0 or not isinstance(box, Mapping):
        return None
    bounds = cast(Mapping[str, float], box)  # CGWindowList's bounds: X, Y, Width, Height as numbers
    name, title = row.get("kCGWindowOwnerName"), row.get("kCGWindowName")
    return Window(
        id=cast(int, row["kCGWindowNumber"]),
        pid=cast(int, row["kCGWindowOwnerPID"]),
        app=name if isinstance(name, str) else "",
        title=title if isinstance(title, str) else "",
        frame=Rect(x=bounds["X"], y=bounds["Y"], width=bounds["Width"], height=bounds["Height"]),
    )


def windows() -> list[Window]:
    """The normal (layer 0) windows on screen, front to back."""
    rows = quartz().CGWindowListCopyWindowInfo(ON_SCREEN_NO_DESKTOP, 0)
    return [window for row in rows if (window := _window(row)) is not None]


def app_names(window: Window) -> tuple[str, ...]:
    """The names the app of ``window`` goes by: its shown name, bundle file name and bundle id."""
    running = appkit().NSRunningApplication.runningApplicationWithProcessIdentifier_(window.pid)
    if running is None:
        return (window.app,)
    url = running.bundleURL()
    return window.app, url.lastPathComponent() if url else "", running.bundleIdentifier() or ""


def front_window(app: str | None) -> Window:
    """The frontmost on-screen window of the app ``app`` names, or the frontmost window when ``app`` is None.

    Read from the window server's live list: NSWorkspace's app lists only update on a Cocoa run loop, which the
    daemon does not run."""
    for window in windows():
        if app is None or names_match(app, app_names(window)):
            return window
    raise DesktopError(
        f"no on-screen window of an app named {app!r}; open the app first" if app else "no window on screen"
    )


def _grab(arguments: list[str], folder: Path) -> Path:
    out = folder / "shot.png"
    command = [SCREENCAPTURE, "-x", "-t", "png", *arguments, str(out)]
    done = subprocess.run(command, capture_output=True, timeout=CAPTURE_TIMEOUT_S, check=False)  # noqa: S603 - fixed binary, typed arguments
    if done.returncode != 0 or not out.exists():
        message = f"screencapture failed: args={arguments} code={done.returncode} stderr={done.stderr.decode()[:300]!r}"
        raise DesktopError(message)
    return out


def _encode(path: Path, max_edge: int) -> tuple[bytes, int, int]:
    """The PNG at ``path`` shrunk to ``max_edge`` and encoded as JPEG, with its width and height."""
    q = quartz()
    source = q.CGImageSourceCreateWithURL(appkit().NSURL.fileURLWithPath_(str(path)), None)
    if source is None:
        raise DesktopError(f"ImageIO cannot read the screenshot at {path}")
    options: dict[str, object] = {
        "kCGImageSourceThumbnailMaxPixelSize": max_edge,
        "kCGImageSourceCreateThumbnailFromImageAlways": True,
    }
    image: CFObject | None = q.CGImageSourceCreateThumbnailAtIndex(source, 0, options)
    if image is None:
        raise DesktopError(f"ImageIO cannot shrink the screenshot at {path} to {max_edge} px")
    data = appkit().NSMutableData.data()
    destination = q.CGImageDestinationCreateWithData(data, "public.jpeg", 1, None)
    if destination is None:
        raise DesktopError("ImageIO cannot create a JPEG encoder")
    q.CGImageDestinationAddImage(destination, image, {"kCGImageDestinationLossyCompressionQuality": JPEG_QUALITY})
    if not q.CGImageDestinationFinalize(destination):
        raise DesktopError("ImageIO could not encode the screenshot as JPEG")
    return bytes(data.bytes()[: data.length()]), q.CGImageGetWidth(image), q.CGImageGetHeight(image)


def _shoot(arguments: list[str], area: Rect, max_edge: int) -> tuple[bytes, Picture]:
    with tempfile.TemporaryDirectory(prefix="lekas-shot-") as folder:
        jpeg, width, height = _encode(_grab(arguments, Path(folder)), max_edge)
    return jpeg, Picture(area=area, width=width, height=height)


def window_shot(window: Window, max_edge: int) -> tuple[bytes, Picture]:
    """A JPEG of ``window`` alone (also when covered), at most ``max_edge`` px on its longer side."""
    return _shoot(["-o", "-l", str(window.id)], window.frame, max_edge)


def region_shot(area: Rect, max_edge: int) -> tuple[bytes, Picture]:
    """A JPEG of ``area`` of the screen, at most ``max_edge`` px on its longer side."""
    region = f"{round(area.x)},{round(area.y)},{round(area.width)},{round(area.height)}"
    return _shoot(["-R", region], area, max_edge)
