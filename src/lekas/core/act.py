"""A batch of browser steps, checked before it runs, and the report of what the batch changed on the page.

Dot's lessons behind the shape: most acts carried one step, so a batch costs one model step for a whole form; clicks
that changed nothing were reported as done, so every click now says when the page did not react; and the report holds
only what changed, not the whole outline again, unless the page changed so much that a diff would be longer.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type Action = Literal[
    "click", "fill", "type", "press", "select", "check", "uncheck", "scroll", "upload", "accept_dialog"
]

_NEEDS_REF: frozenset[str] = frozenset({"click", "fill", "type", "select", "check", "uncheck", "upload"})
_NEEDS_TEXT: frozenset[str] = frozenset({"fill", "type", "press", "select"})
_MAX_DIFF_LINES = 60
_MAX_DIALOG_CHARS = 200
# What Playwright's call log says about one click attempt that could not go through; the last one says why it timed out.
_COVERED = "intercepts pointer events"
_OTHER_BLOCKS: tuple[str, ...] = (
    "element is not visible",
    "element is not enabled",
    "element is not stable",
    "element is outside of the viewport",
)


class Step(BaseModel):
    """One step of a batch: what to do, on which element, with what."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    do: Action
    ref: str | None = Field(default=None, description="Element ref from the outline, e.g. e12")
    text: str | None = Field(
        default=None,
        description="fill/type: the text; press: a key like Enter; select: the option's label; "
        "accept_dialog: the answer to a prompt dialog",
    )
    files: list[str] | None = Field(default=None, description="upload: absolute paths of the files")


class ActInput(BaseModel):
    """Run several steps in one call; the batch stops at the first step that fails."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    steps: list[Step] = Field(min_length=1, max_length=25)
    tab: str | None = Field(default=None, description="Tab id such as t1; omit for the tab used last")


class StepOutcome(BaseModel):
    """How one step went."""

    model_config = ConfigDict(frozen=True)

    step: Step
    note: str  # "ok", "nothing changed", or why it failed
    failed: bool


class AskedDialog(BaseModel):
    """A JavaScript dialog (alert, confirm, prompt, beforeunload) the page opened, and how it was answered."""

    model_config = ConfigDict(frozen=True)

    kind: str
    message: str
    accepted: bool
    answer: str | None  # what an accepted prompt was answered with


class StepError(ValueError):
    """A step that lacks what its action needs; raised before any step of the batch runs."""


def check_steps(steps: list[Step]) -> None:
    """Raise for the first step that cannot run as written, so a batch never half-runs on a typo."""
    for index, step in enumerate(steps, start=1):
        if step.do in _NEEDS_REF and step.ref is None:
            message = f"step {index} ({step.do}) needs a ref from the outline, e.g. e12"
            raise StepError(message)
        if step.do in _NEEDS_TEXT and step.text is None:
            message = f"step {index} ({step.do}) needs text"
            raise StepError(message)
        if step.do == "upload" and not step.files:
            message = f"step {index} (upload) needs files: absolute paths"
            raise StepError(message)


def blocked_by_cover(call_log: str) -> bool:
    """Whether a timed-out click was last stopped by another element on top of its target, not by anything else."""
    last_cover = call_log.rfind(_COVERED)
    return last_cover != -1 and last_cover > max(call_log.rfind(other) for other in _OTHER_BLOCKS)


def action_done(call_log: str) -> bool:
    """Whether a timed-out click, check or uncheck had already acted and was waiting for the navigation it started."""
    return " action done" in call_log


def covered_note(cover: str) -> str:
    """The failure of a click on a covered element; ``cover`` is the covering element's outline line."""
    return f"covered by {cover}; act on it first"


def dialog_note(asked: AskedDialog) -> str:
    """What a step's report says about one dialog: ``the page asked: confirm 'Delete 3 files?'; dismissed``."""
    message = " ".join(asked.message.split())
    if len(message) > _MAX_DIALOG_CHARS:
        message = message[: _MAX_DIALOG_CHARS - 1] + "…"
    if not asked.accepted:
        verdict = "dismissed"
    elif asked.answer is not None:
        verdict = f"accepted with '{asked.answer}'"
    else:
        verdict = "accepted"
    return f"the page asked: {asked.kind} '{message}'; {verdict}"


def with_dialogs(note: str, asked: list[AskedDialog]) -> str:
    """A step's note followed by the dialogs the page opened during it."""
    return "; ".join([note, *(dialog_note(a) for a in asked)])


def outline_diff(before: list[str], after: list[str]) -> tuple[list[str], list[str]]:
    """Lines of ``after`` that ``before`` did not have, and the other way round, each in page order."""
    old = {line.strip() for line in before}
    new = {line.strip() for line in after}
    return [ln for ln in after if ln.strip() not in old], [ln.strip() for ln in before if ln.strip() not in new]


def _step_label(step: Step) -> str:
    target = f" {step.ref}" if step.ref else ""
    return f"{step.do}{target}"


def outcome_lines(outcomes: list[StepOutcome]) -> list[str]:
    """One line per step: its number, action, ref and how it went."""
    return [f"{index}. {_step_label(o.step)}: {o.note}" for index, o in enumerate(outcomes, start=1)]


def change_report(lead: list[str], header: str, before: list[str], after: list[str]) -> str:
    """The lead lines, the page header, then what changed on the page (or the new outline when that is shorter)."""
    lines = [*lead, header]
    added, removed = outline_diff(before, after)
    if not added and not removed:
        lines.append("The outline did not change.")
    elif len(added) + len(removed) > min(_MAX_DIFF_LINES, len(after)):
        lines.append("The page changed; its outline now:")
        lines.extend(after)
    else:
        lines.extend(f"+ {ln}" for ln in added)
        lines.extend(f"- {ln}" for ln in removed)
    return "\n".join(lines)
