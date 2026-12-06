"""Pure parts of computer use: the shapes of windows and screenshots, and app-name matching."""

import re

from pydantic import BaseModel, ConfigDict

BUNDLE_ID = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+){2,}")


class DesktopError(RuntimeError):
    """Computer use could not do what was asked; the message says what and with which inputs."""


class Rect(BaseModel):
    """A rectangle in screen points, origin at the top-left of the main display."""

    model_config = ConfigDict(frozen=True)

    x: float
    y: float
    width: float
    height: float


class Window(BaseModel):
    """An on-screen window: the window server's id, its app's pid and name, its title and frame."""

    model_config = ConfigDict(frozen=True)

    id: int
    pid: int
    app: str
    title: str
    frame: Rect


class Picture(BaseModel):
    """A screenshot: what it shows on the screen and its size in pixels."""

    model_config = ConfigDict(frozen=True)

    area: Rect
    width: int
    height: int


def names_match(query: str, names: tuple[str, ...]) -> bool:
    """Whether ``query`` names an app known by ``names`` (its shown name, bundle file name or bundle id)."""
    wanted = query.casefold().removesuffix(".app")
    return any(name.casefold().removesuffix(".app") == wanted for name in names if name)


def is_bundle_id(name: str) -> bool:
    """Whether ``name`` is a bundle id (``com.apple.calculator``) rather than an app name."""
    return BUNDLE_ID.fullmatch(name) is not None


def picture_text(where: str, picture: Picture) -> str:
    """One line saying what ``picture`` shows and how its pixels map to screen points."""
    area = picture.area
    per_pixel = area.width / picture.width
    return (
        f"{where} at ({area.x:g},{area.y:g}) {area.width:g}x{area.height:g} pt; image {picture.width}x{picture.height}"
        f" px; screen point = ({area.x:g} + px*{per_pixel:.3g}, {area.y:g} + py*{per_pixel:.3g})"
    )
