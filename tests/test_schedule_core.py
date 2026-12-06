"""When schedules fire, across the DST changes of Europe/Helsinki (2027: clocks skip 03:00-04:00 on Mar 28 and repeat
03:00-04:00 on Oct 31)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import TypeAdapter, ValidationError

from lekas.core.schedules import (
    DailyRule,
    EveryHoursRule,
    OnceRule,
    Rule,
    WeekdaysRule,
    WeeklyRule,
    new_schedule,
    next_fire,
)

HELSINKI = "Europe/Helsinki"
_RULE = TypeAdapter[Rule](Rule)


def local(zone: str, text: str) -> float:
    """A wall-clock time in `zone` as Unix seconds."""
    return datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone)).timestamp()


def shown(zone: str, seconds: float | None) -> str | None:
    """Unix seconds as the wall-clock time in `zone`, with its UTC offset."""
    return None if seconds is None else datetime.fromtimestamp(seconds, ZoneInfo(zone)).isoformat()


def fires(rule: Rule, created: str, now: str, zone: str = HELSINKI) -> str | None:
    schedule = new_schedule("s1", "özet", zone, rule, local(zone, created))
    return shown(zone, next_fire(schedule, local(zone, now)))


@pytest.mark.parametrize(
    ("rule", "now", "expected"),
    [
        (DailyRule(kind="daily", hour=8, minute=0), "2027-06-01T07:59:00", "2027-06-01T08:00:00+03:00"),
        (WeekdaysRule(kind="weekdays", hour=8, minute=0), "2027-06-04T09:00:00", "2027-06-07T08:00:00+03:00"),
        (WeeklyRule(kind="weekly", day="wed", hour=9, minute=30), "2027-06-02T09:31:00", "2027-06-09T09:30:00+03:00"),
        (EveryHoursRule(kind="every_hours", hours=6), "2027-06-01T10:00:00", "2027-06-01T16:00:00+03:00"),
    ],
)
def test_each_kind_of_rule_gives_the_next_time_after_now(rule: Rule, now: str, expected: str) -> None:
    assert fires(rule, "2027-06-01T10:00:00", now) == expected


@pytest.mark.parametrize(
    ("rule", "now", "expected"),
    [
        (DailyRule(kind="daily", hour=8, minute=0), "2027-03-27T08:00:00", "2027-03-28T08:00:00+03:00"),
        (DailyRule(kind="daily", hour=3, minute=30), "2027-03-27T12:00:00", "2027-03-28T04:30:00+03:00"),
        (EveryHoursRule(kind="every_hours", hours=24), "2027-03-27T08:00:00", "2027-03-28T09:00:00+03:00"),
        (DailyRule(kind="daily", hour=8, minute=0), "2027-10-30T08:00:00", "2027-10-31T08:00:00+02:00"),
    ],
)
def test_dst_changes_never_skip_or_double_a_day(rule: Rule, now: str, expected: str) -> None:
    """08:00 stays 08:00 (a 23-hour day); 03:30 is shifted past the gap; every 24 hours is elapsed time."""
    created = "2027-03-27T08:00:00" if rule.kind == "every_hours" else "2027-01-01T00:00:00"
    assert fires(rule, created, now) == expected


def test_a_repeated_hour_fires_once_at_its_first_occurrence() -> None:
    rule = DailyRule(kind="daily", hour=3, minute=30)
    schedule = new_schedule("s1", "özet", HELSINKI, rule, local(HELSINKI, "2027-10-30T12:00:00"))
    first = next_fire(schedule, local(HELSINKI, "2027-10-30T12:00:00"))
    assert first is not None
    assert shown(HELSINKI, first) == "2027-10-31T03:30:00+03:00"
    assert shown(HELSINKI, next_fire(schedule, first)) == "2027-11-01T03:30:00+02:00"


def test_once_fires_in_the_future_and_never_after_it_passed() -> None:
    rule = OnceRule(kind="once", at=datetime.fromisoformat("2027-06-01T09:00:00"))
    assert fires(rule, "2027-05-31T20:00:00", "2027-05-31T20:00:00") == "2027-06-01T09:00:00+03:00"
    assert fires(rule, "2027-05-31T20:00:00", "2027-06-01T09:00:00") is None


def test_the_zone_is_stored_per_schedule() -> None:
    rule = DailyRule(kind="daily", hour=8, minute=0)
    assert fires(rule, "2027-06-01T00:00:00", "2027-06-01T00:00:00", "America/New_York") == "2027-06-01T08:00:00-04:00"


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "daily", "hour": 24, "minute": 0},
        {"kind": "weekly", "hour": 8, "minute": 0, "day": "funday"},
        {"kind": "every_hours", "hours": 0},
        {"kind": "once", "at": "2027-06-01T09:00:00+03:00"},
    ],
)
def test_a_rule_that_makes_no_sense_is_refused(bad: dict[str, str | int]) -> None:
    with pytest.raises(ValidationError):
        _RULE.validate_python(bad)


def test_an_unknown_zone_is_refused_with_its_name() -> None:
    with pytest.raises(ValidationError, match="Mars/Olympus"):
        new_schedule("s1", "özet", "Mars/Olympus", DailyRule(kind="daily", hour=8, minute=0), 0.0)
