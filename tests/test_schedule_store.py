"""The schedule store over a real SQLite file: what is saved comes back, due schedules are found, fires are recorded."""

from datetime import datetime
from pathlib import Path

import pytest

from lekas.core.schedules import DailyRule, EveryHoursRule, OnceRule, Schedule, new_schedule
from lekas.store.schedules import ScheduleStore

NOW = 1_800_000_000.0


def sample(schedule_id: str, now: float) -> Schedule:
    rule = DailyRule(kind="daily", hour=8, minute=0)
    return new_schedule(schedule_id, "postamı özetle", "Europe/Helsinki", rule, now)


@pytest.mark.anyio
async def test_schedules_survive_a_restart_with_their_rule_and_zone(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    once = OnceRule(kind="once", at=datetime.fromisoformat("2027-06-01T09:00:00"))
    saved = [
        sample("a", NOW - 1),
        new_schedule("b", "x", "UTC", once, NOW),
        new_schedule("c", "y", "UTC", EveryHoursRule(kind="every_hours", hours=3), NOW + 1),
    ]
    async with ScheduleStore(path) as store:
        for schedule in saved:
            await store.add(schedule)
    async with ScheduleStore(path) as store:
        assert await store.list_all() == saved
        assert await store.get("nope") is None


@pytest.mark.anyio
async def test_due_lists_schedules_whose_time_has_come_and_a_fire_moves_them_on(tmp_path: Path) -> None:
    async with ScheduleStore(tmp_path / "lekas.sqlite3") as store:
        early = sample("early", NOW)
        await store.add(early)
        await store.add(sample("late", NOW + 10 * 86400))
        assert early.next_fire_at is not None
        assert await store.due(early.next_fire_at - 1) == []
        assert [s.schedule_id for s in await store.due(early.next_fire_at)] == ["early"]
        moved = early.model_copy(update={"last_run_id": "run1", "next_fire_at": early.next_fire_at + 86400})
        await store.replace(moved)
        assert await store.due(early.next_fire_at) == []
        after = await store.get("early")
    assert after == moved


@pytest.mark.anyio
async def test_delete_removes_one_schedule_and_replacing_a_missing_one_raises(tmp_path: Path) -> None:
    async with ScheduleStore(tmp_path / "lekas.sqlite3") as store:
        await store.add(sample("a", NOW))
        assert [await store.delete("a"), await store.delete("a")] == [True, False]
        with pytest.raises(LookupError, match="no schedule a"):
            await store.replace(sample("a", NOW))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
