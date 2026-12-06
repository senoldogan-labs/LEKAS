"""What a page shows when a wait did not end the way the model expected: the real blocker, in a few lines.

A wait for a thank-you text that never came is usually a form that did not send: a field the browser calls invalid,
an alert the page printed, or a dialog in the way. Naming it saves the model (and the owner) a guessing round.
"""

from pydantic import BaseModel, ConfigDict

from lekas.core.runs import summarize_input

MAX_INVALID = 5
MAX_ALERTS = 3
MAX_DIALOGS = 2
LINE_LIMIT = 200
NOTHING = "Nothing on the page explains it: no invalid field, alert or dialog."


class InvalidField(BaseModel):
    """A form field the page marks invalid, by its label, with the message it shows or the browser gives."""

    model_config = ConfigDict(frozen=True)

    field: str
    message: str


class PageBlockers(BaseModel):
    """The visible things on a page that explain a form not sending or a page not moving on."""

    model_config = ConfigDict(frozen=True)

    invalid: list[InvalidField]
    alerts: list[str]
    dialogs: list[str]


def _capped[T](items: list[T], limit: int) -> list[T]:
    return items[:limit]


def blockers_lines(found: PageBlockers) -> list[str]:
    """One line per blocker, after a lead line; or the line saying there is none."""
    lines = [
        f'- invalid field "{summarize_input(f.field, LINE_LIMIT)}": '
        f"{summarize_input(f.message, LINE_LIMIT) or 'marked invalid, no message'}"
        for f in _capped(found.invalid, MAX_INVALID)
    ]
    lines += [f"- alert: {summarize_input(text, LINE_LIMIT)}" for text in _capped(found.alerts, MAX_ALERTS)]
    lines += [f'- dialog "{summarize_input(name, LINE_LIMIT)}"' for name in _capped(found.dialogs, MAX_DIALOGS)]
    return ["The page shows instead:", *lines] if lines else [NOTHING]
