"""Inputs of the browser tools that read a page (text, picture, script, tabs) and the pure parts of their answers."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReadTextInput(BaseModel):
    """Read the visible text of a page or of one element, a slice at a time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")
    ref: str | None = Field(default=None, description="Element ref to read only that part, e.g. e40")
    start: int = Field(default=0, ge=0, description="Character to start at, to read on after a cut answer")


class ScreenshotInput(BaseModel):
    """A JPEG of the tab's view, or of one element."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")
    ref: str | None = Field(default=None, description="Element ref to picture only that element")


class EvalInput(BaseModel):
    """Run JavaScript in the page; only for what act and read_text cannot do."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script: str = Field(description="A JS expression or an arrow function, e.g. () => document.forms.length")
    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")


class TabsInput(BaseModel):
    """List this run's tabs, or switch to or close one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    do: Literal["list", "switch", "close"]
    tab: str | None = Field(default=None, description="switch/close: the tab id")


class WaitInput(BaseModel):
    """Wait for something the page does, not for a guessed text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    until: Literal["url_change", "gone", "appears", "quiet"] = Field(
        description="url_change: the URL changes (text: a part the new URL must hold); gone: the element of ref "
        "disappears (a spinner, a sent form); appears: an element with this exact text shows; quiet: the page stops "
        "changing for 500 ms"
    )
    ref: str | None = Field(default=None, description="gone: the element's ref")
    text: str | None = Field(default=None, description="appears: the element's text; url_change: part of the URL")
    timeout_ms: int = Field(default=10_000, ge=100, le=60_000)
    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")


class WaitError(ValueError):
    """A wait that lacks what its condition needs."""


def check_wait(condition: WaitInput) -> None:
    """Raise when ``gone`` has no ref or ``appears`` has no text: such a wait would be met, or fail, for nothing."""
    if condition.until == "gone" and condition.ref is None:
        message = "wait gone needs the ref of the element that should go, e.g. the form or spinner"
        raise WaitError(message)
    if condition.until == "appears" and not condition.text:
        message = "wait appears needs the exact text of the element that should show"
        raise WaitError(message)


def text_slice(text: str, start: int, size: int) -> str:
    """``size`` characters of ``text`` from ``start``, with a last line saying how to read on when more is left."""
    part = text[start : start + size]
    rest = len(text) - start - len(part)
    return part + (f"\n… {rest} more characters: read_text with start={start + len(part)}" if rest > 0 else "")


def requests_note(requests: list[str]) -> str:
    """The requests a script sent, so a send by script is as visible as a click (Dot's lesson: scripts sent mail)."""
    return "\nRequests the script sent: " + ", ".join(requests) if requests else ""
