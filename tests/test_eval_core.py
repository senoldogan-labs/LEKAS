"""Eval scoring and reports on hand-built event lists (pure functions, no daemon)."""

import pytest

from lekas.core.evals import (
    EventOrderError,
    FailedCheck,
    Report,
    RunResult,
    Scenario,
    ScenarioError,
    TimedEvent,
    build_report,
    compare,
    parse_report,
    parse_scenario,
    score,
    select,
    table,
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


def run_of(name: str, *, seconds: float, turns: int, failed: str | None = None) -> RunResult:
    return RunResult(
        scenario=name,
        passed=[],
        failed=[] if failed is None else [FailedCheck(check=failed, why="x")],
        turns=turns,
        first_tool_s=1.0,
        first_delta_s=None,
        total_s=seconds,
        cost_usd=None,
        tool_calls={"Bash": 1},
        failed_tool_calls={},
    )


def test_the_report_takes_medians_and_prints_a_table_and_json() -> None:
    runs = [run_of("a", seconds=s, turns=t) for s, t in [(10.0, 2), (30.0, 4), (20.0, 3)]]
    report = build_report([*runs, run_of("b", seconds=1.0, turns=1, failed="at most 4 turns")])
    first, second = report.scenarios
    assert (first.runs, first.median_total_s, first.median_turns, first.tool_calls) == (3, 20.0, 3, {"Bash": 3})
    assert (second.passed_runs, second.failed_checks) == (0, {"at most 4 turns": 1})
    text = table(report)
    assert text.splitlines()[2].split() == ["a", "3/3", "3.0", "1.0", "-", "20.0", "-"]
    assert "FAILED at most 4 turns (1x)" in text
    assert parse_report("r.json", report.model_dump_json()) == report


def report_of(*runs: RunResult) -> Report:
    return build_report(list(runs))


def test_compare_flags_a_new_failure_and_growth_but_not_noise() -> None:
    base = report_of(
        run_of("slow", seconds=10.0, turns=2),
        run_of("broke", seconds=10.0, turns=2),
        run_of("same", seconds=10.0, turns=2, failed="at most 4 turns"),
        run_of("tiny", seconds=0.01, turns=2),
    )
    now = report_of(
        run_of("slow", seconds=13.0, turns=3),
        run_of("broke", seconds=10.0, turns=2, failed="no tool call failed"),
        run_of("same", seconds=11.0, turns=2, failed="at most 4 turns"),
        run_of("fresh", seconds=99.0, turns=9),
        run_of("tiny", seconds=0.04, turns=2),  # four times slower, but by 0.03 s: noise
    )
    found = {r.scenario: r.reasons for r in compare(base, now, 1.25)}
    assert found == {
        "slow": ["median time (s) 10.0 -> 13.0", "median turns 2.0 -> 3.0"],
        "broke": ["newly fails: no tool call failed"],
    }


def test_report_json_that_is_not_a_report_names_its_file() -> None:
    with pytest.raises(ScenarioError, match=r"^old\.json: not a report"):
        parse_report("old.json", '{"scenarios": 3}')
