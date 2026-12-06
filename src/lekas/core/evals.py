"""Live evals, pure part: scenario files and scoring one run.

A scenario is a prompt plus checks. A run is scored from its ordered events, each stamped with the seconds since the
run started (the adapter in `lekas.evals` measures them). Nothing here reads a file, a clock or the network.
"""

import re
import tomllib
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lekas.core.runs import DeltaEvent, FinishedEvent, LimitEvent, RunEvent, ToolDoneEvent, ToolEvent

Tag = Literal["browser", "desktop", "memory", "macos"]


class ScenarioError(ValueError):
    """A scenario file that cannot be read, with where it came from."""


class EventOrderError(ValueError):
    """A run's events that cannot be from one run (a tool came back that was never called)."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Facts(_Frozen):
    """What a run did, as the checks see it."""

    answer: str
    tools: list[str]
    failed_tools: list[str]
    turns: int
    total_s: float


class AnswerContains(_Frozen):
    """The final answer contains `text` (case-insensitive)."""

    kind: Literal["answer_contains"]
    text: str

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"answer contains {self.text!r}"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return None if self.text.lower() in facts.answer.lower() else f"answer was {facts.answer!r}"


class AnswerMatches(_Frozen):
    """The final answer has a match for the regular expression `pattern`."""

    kind: Literal["answer_matches"]
    pattern: str

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"answer matches /{self.pattern}/"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return None if re.search(self.pattern, facts.answer) else f"answer was {facts.answer!r}"


class ToolCalled(_Frozen):
    """At least one tool whose name starts with `prefix` was called."""

    kind: Literal["tool_called"]
    prefix: str

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"tool called {self.prefix}*"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return None if any(t.startswith(self.prefix) for t in facts.tools) else f"tools called: {facts.tools}"


class NoToolCalled(_Frozen):
    """No tool whose name starts with `prefix` was called (an empty prefix means no tool at all)."""

    kind: Literal["no_tool_called"]
    prefix: str

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"no tool called {self.prefix}*"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        hits = [t for t in facts.tools if t.startswith(self.prefix)]
        return f"called {hits}" if hits else None


class NoToolFailed(_Frozen):
    """Every tool call that came back succeeded."""

    kind: Literal["no_tool_failed"]

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return "no tool call failed"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return f"failed: {facts.failed_tools}" if facts.failed_tools else None


class MaxTurns(_Frozen):
    """The run took at most `limit` turns."""

    kind: Literal["max_turns"]
    limit: int

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"at most {self.limit} turns"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return None if facts.turns <= self.limit else f"took {facts.turns} turns"


class MaxSeconds(_Frozen):
    """The run took at most `limit` seconds from start to its last event."""

    kind: Literal["max_seconds"]
    limit: float

    def describe(self) -> str:
        """The check as one line, as it appears in reports."""
        return f"at most {self.limit:g} s"

    def why_not(self, facts: _Facts) -> str | None:
        """None when the check holds, else the reason it does not."""
        return None if facts.total_s <= self.limit else f"took {facts.total_s:.1f} s"


Check = Annotated[
    AnswerContains | AnswerMatches | ToolCalled | NoToolCalled | NoToolFailed | MaxTurns | MaxSeconds,
    Field(discriminator="kind"),
]


class Scenario(_Frozen):
    """One thing to ask LEKAS and how to tell it went well. `{fixtures}` in the prompt is the fixtures' file:// URL."""

    name: str
    prompt: str
    tags: list[Tag] = Field(default_factory=list)
    checks: list[Check]


def parse_scenario(source: str, text: str) -> Scenario:
    """Read a scenario from TOML text; `source` (a path) goes into the error."""
    try:
        return Scenario.model_validate(tomllib.loads(text))
    except (tomllib.TOMLDecodeError, ValidationError) as error:
        message = f"{source}: not a scenario: {error}"
        raise ScenarioError(message) from error


def select(scenarios: list[Scenario], tag: Tag | None) -> list[Scenario]:
    """The scenarios carrying `tag`, or all of them when no tag is asked for."""
    return scenarios if tag is None else [s for s in scenarios if tag in s.tags]


class TimedEvent(_Frozen):
    """A run event and the seconds since the run started when it arrived."""

    at: float
    event: RunEvent


class FailedCheck(_Frozen):
    """A check that did not hold, and why."""

    check: str
    why: str


class RunResult(_Frozen):
    """What one run of one scenario scored."""

    scenario: str
    passed: list[str]
    failed: list[FailedCheck]
    turns: int
    first_tool_s: float | None
    first_delta_s: float | None
    total_s: float
    cost_usd: float | None
    tool_calls: dict[str, int]
    failed_tool_calls: dict[str, int]


def _run_ended_ok(events: list[TimedEvent]) -> str | None:
    """None when the run finished successfully, else why not."""
    last = events[-1].event if events else None
    if isinstance(last, FinishedEvent):
        return None if last.ok else f"run failed: {last.answer!r}"
    if any(isinstance(e.event, LimitEvent) for e in events):
        return "the plan limit was hit"
    return "the run never finished" if events else "no events arrived"


def _count(names: list[str]) -> dict[str, int]:
    return {name: names.count(name) for name in sorted(set(names))}


def _first_at(events: list[TimedEvent], kind: type[ToolEvent] | type[DeltaEvent]) -> float | None:
    return next((e.at for e in events if isinstance(e.event, kind)), None)


def _tool_names(events: list[TimedEvent]) -> tuple[list[str], list[str]]:
    """The names of the tools called and of those whose call failed, in order."""
    by_id: dict[str, str] = {}
    called: list[str] = []
    failed: list[str] = []
    for timed in events:
        event = timed.event
        if isinstance(event, ToolEvent):
            by_id[event.tool_id] = event.tool
            called.append(event.tool)
        elif isinstance(event, ToolDoneEvent) and not event.ok:
            if event.tool_id not in by_id:
                message = f"tool_done for {event.tool_id!r} without a tool event"
                raise EventOrderError(message)
            failed.append(by_id[event.tool_id])
    return called, failed


def score(scenario: Scenario, events: list[TimedEvent]) -> RunResult:
    """Score one run of `scenario` from its ordered events. A run that did not end ok also fails."""
    called, failed_tools = _tool_names(events)
    finished = events[-1].event if events and isinstance(events[-1].event, FinishedEvent) else None
    facts = _Facts(
        answer=finished.answer if finished else "",
        tools=called,
        failed_tools=failed_tools,
        turns=finished.turns if finished else 0,
        total_s=events[-1].at if events else 0.0,
    )
    outcomes = [("run finished ok", _run_ended_ok(events))]
    outcomes += [(c.describe(), c.why_not(facts)) for c in scenario.checks]
    return RunResult(
        scenario=scenario.name,
        passed=[label for label, why in outcomes if why is None],
        failed=[FailedCheck(check=label, why=why) for label, why in outcomes if why is not None],
        turns=facts.turns,
        first_tool_s=_first_at(events, ToolEvent),
        first_delta_s=_first_at(events, DeltaEvent),
        total_s=facts.total_s,
        cost_usd=finished.cost_usd if finished else None,
        tool_calls=_count(called),
        failed_tool_calls=_count(failed_tools),
    )
