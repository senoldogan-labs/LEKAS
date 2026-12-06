"""What a run tells the owner while it works: typed events and the one-line Turkish status."""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class StatusEvent(BaseModel):
    """The live one-line status beside LEKAS's face ("Web'de arıyor")."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["status"]
    text: str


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


class ToolDoneEvent(BaseModel):
    """A tool call that came back."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["tool_done"]
    tool_id: str
    ok: bool


class LimitEvent(BaseModel):
    """The plan's usage limit was hit; work can resume at `resets_at` (Unix seconds)."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["limit"]
    resets_at: int | None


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


RunEvent = Annotated[
    StatusEvent | DeltaEvent | ToolEvent | ToolDoneEvent | LimitEvent | SteeredEvent | FinishedEvent,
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


_STATUS_BY_TOOL: dict[str, str] = {
    "Bash": "Komut çalıştırıyor",
    "Read": "Dosya okuyor",
    "Edit": "Dosya düzenliyor",
    "Write": "Dosya yazıyor",
    "Grep": "Dosyalarda arıyor",
    "Glob": "Dosyalarda arıyor",
    "WebSearch": "Web'de arıyor",
    "WebFetch": "Sayfa okuyor",
    "Task": "Yardımcı ajan çalıştırıyor",
}

_STATUS_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("mcp__lekas__browser_", "Tarayıcıda çalışıyor"),
    ("mcp__lekas__desktop_", "Mac'te çalışıyor"),
    ("mcp__lekas__mail_", "Postaya bakıyor"),
    ("mcp__lekas__memory_", "Hafızaya bakıyor"),
    ("mcp__", "Araç kullanıyor"),
)

THINKING_STATUS = "Düşünüyor"
WRITING_STATUS = "Yazıyor"


def status_for_tool(tool: str) -> str:
    """The owner-facing status line for a tool call."""
    if tool in _STATUS_BY_TOOL:
        return _STATUS_BY_TOOL[tool]
    for prefix, status in _STATUS_BY_PREFIX:
        if tool.startswith(prefix):
            return status
    return "Çalışıyor"


def summarize_input(text: str, limit: int) -> str:
    """A tool input cut to `limit` characters on one line, for the run record and the status card."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
