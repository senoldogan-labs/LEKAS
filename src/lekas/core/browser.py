"""Typed inputs and results of the browser tools, and how a result is written for the model (few tokens)."""

from pydantic import BaseModel, ConfigDict, Field


class OpenInput(BaseModel):
    """Open a URL in a new tab of the run, or in the given tab."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(description="Absolute URL, e.g. https://example.com/login")
    tab: str | None = Field(default=None, description="A tab id such as t1 to load the URL in; omit for a new tab")


class SnapshotInput(BaseModel):
    """Read the outline of a tab again."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")


class PageView(BaseModel):
    """What a tab shows: its id, where it is, and the outline of its page."""

    model_config = ConfigDict(frozen=True)

    tab: str
    url: str
    title: str
    outline: str
    partial: bool  # the snapshot timed out on a heavy page and only its upper levels are shown


def page_view_text(view: PageView) -> str:
    """A page view as the text a tool returns: one header line, then the outline."""
    partial = " (partial: the page was too heavy for a full outline)" if view.partial else ""
    return f"[{view.tab}] {view.title} | {view.url}{partial}\n{view.outline}"
