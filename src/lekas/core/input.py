"""What the owner does on a held run's page from the phone: taps, scrolls, keys and text, as the apps send them.

Positions are fractions of the picture (0..1); the browser layer turns them into CSS pixels with the page's viewport.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_EVENTS = 64  # events in one request
MAX_TEXT = 500  # characters in one `text` event
MAX_WHEEL_PX = 4000.0  # the farthest one wheel event scrolls, in CSS pixels
MAX_MODIFIERS = 4
MODIFIERS = frozenset({"Alt", "Control", "ControlOrMeta", "Meta", "Shift"})  # Playwright's modifier key names

type Fraction = Annotated[float, Field(ge=0.0, le=1.0)]
type Button = Literal["left", "right"]
type Clicks = Annotated[int, Field(ge=1, le=3)]
type WheelDelta = Annotated[float, Field(ge=-MAX_WHEEL_PX, le=MAX_WHEEL_PX)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class MoveEvent(_Frozen):
    """The pointer moves."""

    kind: Literal["move"]
    x: Fraction
    y: Fraction


class DownEvent(_Frozen):
    """A mouse button goes down; `clicks` counts the press in a double or triple click."""

    kind: Literal["down"]
    x: Fraction
    y: Fraction
    button: Button
    clicks: Clicks


class UpEvent(_Frozen):
    """A mouse button goes up."""

    kind: Literal["up"]
    x: Fraction
    y: Fraction
    button: Button
    clicks: Clicks


class WheelEvent(_Frozen):
    """The page scrolls by `dx`, `dy` CSS pixels under the pointer."""

    kind: Literal["wheel"]
    x: Fraction
    y: Fraction
    dx: WheelDelta
    dy: WheelDelta


class KeyEvent(_Frozen):
    """A key press by its Playwright name, with up to four modifiers: ``Enter``, ``Shift+Tab``, ``a``."""

    kind: Literal["key"]
    key: Annotated[str, Field(min_length=1, max_length=40)]

    @field_validator("key")
    @classmethod
    def _is_a_key_press(cls, key: str) -> str:
        problem = key_problem(key)
        if problem is not None:
            raise ValueError(problem)
        return key


class TextEvent(_Frozen):
    """Text typed at once into the focused field."""

    kind: Literal["text"]
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]


type InputEvent = Annotated[
    MoveEvent | DownEvent | UpEvent | WheelEvent | KeyEvent | TextEvent, Field(discriminator="kind")
]


class InputBatch(_Frozen):
    """The events of one request, in the order they happened."""

    events: Annotated[list[InputEvent], Field(min_length=1, max_length=MAX_EVENTS)]


class InputAccepted(_Frozen):
    """The events were dispatched; `width` and `height` are the viewport their positions were turned into."""

    accepted: int
    url: str
    width: int
    height: int


def css_position(x: float, y: float, width: int, height: int) -> tuple[float, float]:
    """A position as fractions of the picture, in CSS pixels of a viewport `width` by `height`."""
    return x * width, y * height


def key_chord(key: str) -> tuple[tuple[str, ...], str]:
    """Split a key press into its modifiers and the key pressed last: ``Shift+Tab`` is (("Shift",), "Tab").

    The plus key is written as itself: ``+`` alone, or ``Control++`` with a modifier.
    """
    if key == "+":
        return (), "+"
    if key.endswith("++"):
        return tuple(key.removesuffix("++").split("+")), "+"
    head, _, last = key.rpartition("+")
    return (tuple(head.split("+")) if head else ()), last


def key_problem(key: str) -> str | None:
    """Why `key` is not a key press (no key after the modifiers, too many modifiers, an unknown one), else None."""
    modifiers, last = key_chord(key)
    unknown = [name for name in modifiers if name not in MODIFIERS]
    if not last:
        return f"{key!r} has no key after its modifiers"
    if len(modifiers) > MAX_MODIFIERS:
        return f"a key press has at most {MAX_MODIFIERS} modifiers, got {len(modifiers)}"
    if unknown:
        return f"unknown modifier {unknown[0]!r}; the modifiers are {sorted(MODIFIERS)}"
    return None
