"""Schedules: when a prompt starts as a run, in the zone the owner set on the schedule.

Pure: the caller passes the time (Unix seconds). Daily, weekdays, weekly and once are wall-clock times in the
schedule's zone: a time the clock skips (spring forward) fires after the gap, shifted by its length; a time the clock
repeats (fall back) fires at its first occurrence, so a day never fires twice. "Every N hours" is elapsed time from
the schedule's creation, so DST does not move it.
"""

import math
from datetime import datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, field_validator

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DAY_NUMBER: dict[Weekday, int] = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_SEARCH_DAYS = range(-1, 9)  # the day before covers a gap at midnight; 8 days cover any weekly rule


class _ClockRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    hour: int = Field(ge=0, le=23, description="Hour of the day, 0-23, in the schedule's zone.")
    minute: int = Field(ge=0, le=59, description="Minute of the hour, 0-59.")


class DailyRule(_ClockRule):
    """Every day at a time."""

    kind: Literal["daily"]


class WeekdaysRule(_ClockRule):
    """Monday to Friday at a time."""

    kind: Literal["weekdays"]


class WeeklyRule(_ClockRule):
    """One day of the week at a time."""

    kind: Literal["weekly"]
    day: Weekday


class EveryHoursRule(BaseModel):
    """Every N hours of elapsed time, counted from when the schedule was made."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["every_hours"]
    hours: int = Field(ge=1, description="Hours between runs.")


class OnceRule(BaseModel):
    """One time only, as a local date and time without an offset (e.g. 2026-12-07T09:00:00)."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["once"]
    at: NaiveDatetime


Rule = Annotated[DailyRule | WeekdaysRule | WeeklyRule | EveryHoursRule | OnceRule, Field(discriminator="kind")]
ClockRule = DailyRule | WeekdaysRule | WeeklyRule


def zone_of(name: str) -> ZoneInfo:
    """The IANA zone called `name`; raise ValueError naming it when there is none."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        message = f"unknown time zone {name!r}: use an IANA name such as Europe/Helsinki"
        raise ValueError(message) from error


class Schedule(BaseModel):
    """A prompt that starts as a run when `next_fire_at` comes; None means it has nothing left to fire."""

    model_config = ConfigDict(frozen=True)
    schedule_id: str
    prompt: str
    zone: str
    rule: Rule
    created_at: float
    next_fire_at: float | None
    last_fired_at: float | None
    last_run_id: str | None

    @field_validator("zone")
    @classmethod
    def _known_zone(cls, name: str) -> str:
        zone_of(name)
        return name


def _runs_on(rule: ClockRule, weekday: int) -> bool:
    if isinstance(rule, WeekdaysRule):
        return weekday <= _DAY_NUMBER["fri"]
    if isinstance(rule, WeeklyRule):
        return weekday == _DAY_NUMBER[rule.day]
    return True


def _next_on_clock(rule: ClockRule, zone: ZoneInfo, now: float) -> float:
    today = datetime.fromtimestamp(now, zone).date()
    for offset in _SEARCH_DAYS:
        day = today + timedelta(days=offset)
        if not _runs_on(rule, day.weekday()):
            continue
        at = datetime(day.year, day.month, day.day, rule.hour, rule.minute, tzinfo=zone).timestamp()
        if at > now:
            return at
    message = f"no fire time found within {len(_SEARCH_DAYS)} days of {now} for {rule} in {zone}"
    raise ValueError(message)


def next_fire(schedule: Schedule, now: float) -> float | None:
    """The first time after `now` the schedule fires, or None when it never fires again (a past `once`)."""
    rule = schedule.rule
    if isinstance(rule, EveryHoursRule):
        step = rule.hours * 3600
        elapsed = max(now - schedule.created_at, 0.0)
        return schedule.created_at + (math.floor(elapsed / step) + 1) * step
    zone = zone_of(schedule.zone)
    if isinstance(rule, OnceRule):
        at = rule.at.replace(tzinfo=zone).timestamp()
        return at if at > now else None
    return _next_on_clock(rule, zone, now)


def new_schedule(schedule_id: str, prompt: str, zone: str, rule: Rule, now: float) -> Schedule:
    """A schedule made at `now`, with its first fire time set."""
    made = Schedule(
        schedule_id=schedule_id,
        prompt=prompt,
        zone=zone,
        rule=rule,
        created_at=now,
        next_fire_at=None,
        last_fired_at=None,
        last_run_id=None,
    )
    return made.model_copy(update={"next_fire_at": next_fire(made, now)})
