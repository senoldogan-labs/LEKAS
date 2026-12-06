"""What a run tells the owner while it works: typed events and the one-line Turkish status."""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lekas.core.attachments import Attachment


class StatusEvent(BaseModel):
    """The live one-line status beside LEKAS's face ("Web'de arıyor")."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["status"]
    text: str
    target: str | None = Field(
        default=None, description="The host or app the status acts on, e.g. duunitori.fi or Takvim; never a full URL"
    )


class DeltaEvent(BaseModel):
    """A piece of the answer as it is written."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["delta"]
    text: str


class ToolEvent(BaseModel):
    """A tool the engine called, with a short view of its input."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["tool"]
    tool_id: str
    tool: str
    summary: str
    label: str | None = None  # the Turkish line of the call ("Sayfa açılıyor"); None in runs recorded before it
    target: str | None = None  # the host or app the call acts on, when known and safe to show
    input: str | None = None  # the whole input as JSON, cut at DETAIL_LIMIT, for the opened chip


class ToolDoneEvent(BaseModel):
    """A tool call that came back."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["tool_done"]
    tool_id: str
    ok: bool
    output: str | None = None  # what the tool answered (text parts), cut at DETAIL_LIMIT, for the opened chip


class ThinkingEvent(BaseModel):
    """The model's summarized thinking before a step, shown folded under "Düşünce"."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["thinking"]
    text: str


class LimitEvent(BaseModel):
    """The plan's usage limit was hit; work can resume at `resets_at` (Unix seconds)."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["limit"]
    resets_at: int | None


class HeldEvent(BaseModel):
    """The owner took the run's browser over: its browser tools wait until it is handed back."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["held"]
    by: Literal["owner"]


class ReleasedEvent(BaseModel):
    """The owner handed the run's browser back (or the run was stopped while held)."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["released"]
    by: Literal["owner"]


class FinishedEvent(BaseModel):
    """The run ended: its answer, whether it succeeded, and what it cost."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["finished"]
    ok: bool
    answer: str
    turns: int
    duration_ms: int
    cost_usd: float | None
    session_id: str


class SteeredEvent(BaseModel):
    """The owner's message reached the engine mid-run; it applies from the engine's next step."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["steered"]
    text: str


class AttachmentsEvent(BaseModel):
    """The files the owner sent with the prompt: the run's first event, so history shows them with the message."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["attachments"]
    files: list[Attachment]  # GET /attachments/{id} gives each file's bytes


class SteerDroppedEvent(BaseModel):
    """A message the owner typed that the agent never took in, because the run ended first."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["steer_dropped"]
    text: str


RunEvent = Annotated[
    StatusEvent
    | AttachmentsEvent
    | DeltaEvent
    | ToolEvent
    | ToolDoneEvent
    | ThinkingEvent
    | LimitEvent
    | SteeredEvent
    | SteerDroppedEvent
    | HeldEvent
    | ReleasedEvent
    | FinishedEvent,
    Field(discriminator="kind"),
]

RunState = Literal["running", "done", "failed", "stopped", "interrupted"]


class RunSummary(BaseModel):
    """One run in the list of runs."""

    model_config = ConfigDict(frozen=True)
    run_id: str
    prompt: str
    started_at: float
    state: RunState
    revision: int  # the run list's cursor: this summary is the run's newest as of this revision


class NumberedEvent(BaseModel):
    """A run event with its place in the run (0, 1, 2, ...), so a client can resume after `seq`."""

    model_config = ConfigDict(frozen=True)
    seq: int
    event: RunEvent


def state_after(event: RunEvent) -> RunState | None:
    """The run state an event leads to, or None when the run goes on."""
    if isinstance(event, FinishedEvent):
        return "done" if event.ok else "failed"
    return None


class SteerLedger:
    """The owner's messages written to the engine, by id, until the engine reports taking each one in."""

    def __init__(self) -> None:
        self._waiting: dict[str, str] = {}  # message id -> text, in the order written

    def sent(self, message_id: str, text: str) -> None:
        """A message was written to the engine."""
        self._waiting[message_id] = text

    def taken(self, message_ids: Sequence[str]) -> list[SteeredEvent]:
        """The engine took these messages in; one `steered` event for each that was waiting (a repeat gives none)."""
        return [
            SteeredEvent(kind="steered", text=self._waiting.pop(message_id))
            for message_id in message_ids
            if message_id in self._waiting
        ]

    def unsettled(self) -> list[str]:
        """The texts written but not yet taken in, in the order written."""
        return list(self._waiting.values())


STOPPED_ANSWER = "Durduruldu"
INTERRUPTED_ANSWER = "Daemon yeniden başladığı için çalışma yarıda kaldı"


def stopped_event() -> FinishedEvent:
    """The end of a run the owner stopped."""
    return _cut_short(STOPPED_ANSWER)


def interrupted_event() -> FinishedEvent:
    """The end of a run that a daemon restart cut."""
    return _cut_short(INTERRUPTED_ANSWER)


def _cut_short(answer: str) -> FinishedEvent:
    return FinishedEvent(kind="finished", ok=False, answer=answer, turns=0, duration_ms=0, cost_usd=None, session_id="")


THINKING_STATUS = "Düşünüyor"
HELD_STATUS = "Sen kullanıyorsun"


def held_events() -> list[RunEvent]:
    """What a run records when the owner takes its browser over: the hold, and the status line that says so."""
    return [HeldEvent(kind="held", by="owner"), StatusEvent(kind="status", text=HELD_STATUS)]


def released_events() -> list[RunEvent]:
    """What a run records when the owner hands its browser back: the release, and the status line back to thinking."""
    return [ReleasedEvent(kind="released", by="owner"), StatusEvent(kind="status", text=THINKING_STATUS)]


def handback_note(url: str | None) -> str:
    """What the model is told in its next browser result after the owner used the page."""
    where = "has no open tab" if url is None else f"is now at {url}"
    return f"The owner used the page meanwhile; it {where}."


WRITING_STATUS = "Yazıyor"


DETAIL_LIMIT = 4000


def cut_detail(text: str, limit: int) -> str:
    """A tool's input or output kept as written (lines and all), cut to `limit` characters."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summarize_input(text: str, limit: int) -> str:
    """A tool input cut to `limit` characters on one line, for the run record and the status card."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
