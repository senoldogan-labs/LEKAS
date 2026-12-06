"""Act steps on a Mac app, key chords, and what a step changed in the window's outline. Pure."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MODIFIERS = {"cmd": 1 << 20, "shift": 1 << 17, "alt": 1 << 19, "ctrl": 1 << 18, "fn": 1 << 23}
ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl", "enter": "return", "esc": "escape"}
F_KEYS = (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111)
# macOS virtual key codes (ANSI layout) by key name.
KEY_CODES = {
    **dict(zip("asdfhgzxcv", (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), strict=True)),
    **dict(zip("bqweryt123465", (11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23), strict=True)),
    **dict(zip("=97-80]ou[ip", (24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35), strict=True)),
    **dict(zip("lj'k;\\,/nm.`", (37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 50), strict=True)),
    "return": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53, "forwarddelete": 117,
    "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "left": 123, "right": 124, "down": 125, "up": 126,
    **{f"f{n}": code for n, code in enumerate(F_KEYS, start=1)},
}  # fmt: skip
CHANGE_LINES = 12
REF = re.compile(r"^\[e\d+\] ")


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Press(Step):
    """Press a control by ref (AXPress; a pointer click at its centre when it has no press action)."""

    do: Literal["press"]
    ref: str


class SetValue(Step):
    """Set a text field's, slider's or similar control's value by ref."""

    do: Literal["set_value"]
    ref: str
    text: str


class TypeText(Step):
    """Type text as key presses into the app (into ``ref`` when given, else where its focus is)."""

    do: Literal["type"]
    text: str
    ref: str | None = None


class Keys(Step):
    """Press a key chord in the app, such as ``cmd+s`` or ``return``."""

    do: Literal["keys"]
    chord: str


class Click(Step):
    """Click a screen point (moves the pointer; only when the app's window is on top there)."""

    do: Literal["click"]
    x: float
    y: float


type AnyStep = Annotated[Press | SetValue | TypeText | Keys | Click, Field(discriminator="do")]


class Chord(BaseModel):
    """A key code with its modifier flags."""

    model_config = ConfigDict(frozen=True)

    key_code: int
    flags: int
    character: str | None  # the key's own character, sent with the event so any keyboard layout reads it right


def parse_chord(chord: str) -> Chord:
    """``cmd+shift+s`` as a key code and modifier flags; raises ValueError naming an unknown part."""
    parts = [ALIASES.get(part, part) for part in chord.lower().replace(" ", "").split("+")]
    *modifiers, key = parts
    unknown = [part for part in modifiers if part not in MODIFIERS] + ([] if key in KEY_CODES else [key])
    if unknown or not key:
        raise ValueError(f"unknown key {unknown or [chord]} in chord {chord!r}")
    flags = 0
    for modifier in modifiers:
        flags |= MODIFIERS[modifier]
    return Chord(key_code=KEY_CODES[key], flags=flags, character=key if len(key) == 1 else None)


def outline_change(before: str, after: str) -> str:
    """What changed between two outlines, refs ignored: removed lines as ``- ...``, added ones (with their new refs)
    as ``+ ...``, at most CHANGE_LINES lines."""
    old = {REF.sub("", line.strip()) for line in before.splitlines()}
    new_lines = [line.strip() for line in after.splitlines()]
    new = {REF.sub("", line) for line in new_lines}
    removed = [f"- {line}" for line in sorted(old - new)]
    added = [f"+ {line}" for line in new_lines if REF.sub("", line) not in old]
    change = removed + added
    if not change:
        return "no visible change"
    more = [f"… {len(change) - CHANGE_LINES} more"] if len(change) > CHANGE_LINES else []
    return "\n".join(change[:CHANGE_LINES] + more)
