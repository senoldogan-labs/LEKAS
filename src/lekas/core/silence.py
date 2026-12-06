"""What the status line says when nothing has come for a while: the wait, how long, and on whom.

Pure: the tracker is told when messages arrive and asked what is due; the engine adapter owns the clock and the
waiting. It only tells the truth about a step that stays silent; it never cuts or retries one.
"""

from lekas.core.runs import THINKING_STATUS, RunEvent, StatusEvent, ToolDoneEvent, ToolEvent
from lekas.core.status import LEKAS_PREFIX

# Seconds of silence at which the line is updated: not every second, so the line does not flicker.
SILENCE_STEPS: tuple[float, ...] = (20.0, 45.0, 90.0, 180.0)
SILENCE_REPEAT_S = 180.0  # after the last step the line is updated this often
MODEL_WAIT = "Model yanıtı bekleniyor"
_MINUTES_FROM = 120.0  # from this many seconds the wait is shown in minutes

_TOOL_WAIT: tuple[tuple[str, str], ...] = (
    (f"{LEKAS_PREFIX}browser_", "Sayfanın yanıtı bekleniyor"),
    (f"{LEKAS_PREFIX}desktop_", "Uygulamanın yanıtı bekleniyor"),
    ("Web", "Web'in yanıtı bekleniyor"),
    ("Bash", "Komutun bitmesi bekleniyor"),
)
_OTHER_TOOL_WAIT = "Aracın yanıtı bekleniyor"


def wait_reason(tool: str | None) -> str:
    """Who the run waits on: the model when no tool is in flight, else the tool's family."""
    if tool is None:
        return MODEL_WAIT
    return next((reason for prefix, reason in _TOOL_WAIT if tool.startswith(prefix)), _OTHER_TOOL_WAIT)


def waited_text(seconds: float) -> str:
    """``45 sn`` up to two minutes, ``3 dk`` from then on."""
    return f"{round(seconds)} sn" if seconds < _MINUTES_FROM else f"{round(seconds / 60)} dk"


def step_time(step: int) -> float:
    """Seconds of silence at which update number ``step`` (0, 1, 2 …) is due."""
    if step < len(SILENCE_STEPS):
        return SILENCE_STEPS[step]
    return SILENCE_STEPS[-1] + (step - len(SILENCE_STEPS) + 1) * SILENCE_REPEAT_S


class SilenceTracker:
    """Silence of one run: since when nothing came, which tools are in flight, and what the line said before."""

    def __init__(self, now: float) -> None:
        self._since = now
        self._reported = 0  # updates already made for this silence
        self._on_screen = False  # whether the line shows a silence update now
        self._in_flight: dict[str, str] = {}  # tool id -> tool name, in call order
        self._real = StatusEvent(kind="status", text=THINKING_STATUS)  # the last line that was not a silence update

    def alive(self, now: float) -> StatusEvent | None:
        """Something came from the model or a tool; the line the silence update covered, when one was shown."""
        self._since = now
        self._reported = 0
        if not self._on_screen:
            return None
        self._on_screen = False
        return self._real

    def seen(self, event: RunEvent) -> None:
        """Note an event on its way out: the line it sets, and which tools are in flight."""
        if isinstance(event, StatusEvent):
            self._real = event
        elif isinstance(event, ToolEvent):
            self._in_flight[event.tool_id] = event.tool
        elif isinstance(event, ToolDoneEvent):
            self._in_flight.pop(event.tool_id, None)

    def seconds_until_due(self, now: float) -> float:
        """How long until the next update, 0 when it is due."""
        return max(0.0, self._since + step_time(self._reported) - now)

    def due(self, now: float) -> StatusEvent | None:
        """The silence update owed now, or None when the next step has not come yet."""
        silent = now - self._since
        step = self._reported
        if silent < step_time(step):
            return None
        while silent >= step_time(step + 1):
            step += 1  # a late check reports the step it is in, not the ones it missed
        self._reported = step + 1
        self._on_screen = True
        tool = next(iter(self._in_flight.values()), None)
        target = self._real.target if tool is not None else None
        return StatusEvent(kind="status", text=f"{wait_reason(tool)} · {waited_text(step_time(step))}", target=target)
