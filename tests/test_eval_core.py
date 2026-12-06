"""Eval scenarios and scoring on hand-built event lists (pure functions, no daemon)."""

import pytest

from lekas.core.evals import (
    EventOrderError,
    RunResult,
    Scenario,
    ScenarioError,
    TimedEvent,
    parse_scenario,
    score,
    select,
)
from lekas.core.runs import DeltaEvent, FinishedEvent, LimitEvent, RunEvent, StatusEvent, ToolDoneEvent, ToolEvent

SCENARIO = """
name = "form"
prompt = "Fill {fixtures}/form.html"
tags = ["browser"]

[[checks]]
kind = "answer_contains"
text = "signed up"

[[checks]]
kind = "answer_matches"
pattern = "Thanks.*up"

[[checks]]
kind = "tool_called"
prefix = "mcp__lekas__browser_"

[[checks]]
kind = "no_tool_failed"

[[checks]]
kind = "max_turns"
limit = 4

[[checks]]
kind = "max_seconds"
limit = 30
"""


def at(seconds: float, event: RunEvent) -> TimedEvent:
    return TimedEvent(at=seconds, event=event)


def tool(tool_id: str, name: str) -> RunEvent:
    return ToolEvent(kind="tool", tool_id=tool_id, tool=name, summary="")


def done(tool_id: str, *, ok: bool) -> RunEvent:
    return ToolDoneEvent(kind="tool_done", tool_id=tool_id, ok=ok)


def finished(answer: str, *, ok: bool = True, turns: int = 3, cost: float | None = 0.02) -> RunEvent:
    return FinishedEvent(
        kind="finished", ok=ok, answer=answer, turns=turns, duration_ms=1, cost_usd=cost, session_id="s"
    )


def good_run() -> list[TimedEvent]:
    return [
        at(0.4, StatusEvent(kind="status", text="Düşünüyor")),
        at(2.0, tool("a", "mcp__lekas__browser_open")),
        at(3.5, done("a", ok=True)),
        at(4.0, tool("b", "mcp__lekas__browser_act")),
        at(5.0, done("b", ok=True)),
        at(6.0, DeltaEvent(kind="delta", text="Thanks")),
        at(9.0, finished("Thanks, you are signed up.")),
    ]


def result_of(events: list[TimedEvent]) -> RunResult:
    return score(parse_scenario("form.toml", SCENARIO), events)


def test_a_good_run_passes_every_check_and_reports_its_numbers() -> None:
    result = result_of(good_run())
    assert result.failed == []
    assert len(result.passed) == 7
    assert (result.turns, result.total_s, result.cost_usd) == (3, 9.0, 0.02)
    assert (result.first_tool_s, result.first_delta_s) == (2.0, 6.0)
    assert result.tool_calls == {"mcp__lekas__browser_act": 1, "mcp__lekas__browser_open": 1}
    assert result.failed_tool_calls == {}


def test_failed_checks_say_why() -> None:
    events = [
        at(1.0, tool("a", "Bash")),
        at(2.0, done("a", ok=False)),
        at(40.0, finished("no luck", turns=9)),
    ]
    result = result_of(events)
    why = {f.check: f.why for f in result.failed}
    assert why["answer contains 'signed up'"] == "answer was 'no luck'"
    assert why["tool called mcp__lekas__browser_*"] == "tools called: ['Bash']"
    assert why["no tool call failed"] == "failed: ['Bash']"
    assert why["at most 4 turns"] == "took 9 turns"
    assert why["at most 30 s"] == "took 40.0 s"
    assert result.failed_tool_calls == {"Bash": 1}
    assert result.first_delta_s is None


@pytest.mark.parametrize(
    ("events", "why"),
    [
        ([], "no events arrived"),
        ([at(1.0, tool("a", "Bash"))], "the run never finished"),
        ([at(1.0, LimitEvent(kind="limit", resets_at=5))], "the plan limit was hit"),
        ([at(1.0, finished("boom", ok=False))], "run failed: 'boom'"),
    ],
)
def test_a_run_that_did_not_end_ok_fails_its_own_check(events: list[TimedEvent], why: str) -> None:
    failed = {f.check: f.why for f in result_of(events).failed}
    assert failed["run finished ok"] == why


def test_a_tool_that_came_back_without_being_called_is_an_error() -> None:
    with pytest.raises(EventOrderError, match="'ghost'"):
        result_of([at(1.0, done("ghost", ok=False))])


def test_scenarios_are_selected_by_tag() -> None:
    plain = Scenario.model_validate({"name": "plain", "prompt": "hi", "checks": []})
    form = parse_scenario("form.toml", SCENARIO)
    assert select([plain, form], "browser") == [form]
    assert select([plain, form], None) == [plain, form]


@pytest.mark.parametrize("text", ["name = ", 'name = "x"\nprompt = "p"\n[[checks]]\nkind = "max_turns"'])
def test_a_broken_scenario_names_its_file(text: str) -> None:
    with pytest.raises(ScenarioError, match=r"^broken\.toml: not a scenario"):
        parse_scenario("broken.toml", text)
