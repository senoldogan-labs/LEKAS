"""Schedules in SQLite: what to run when, and the run each schedule last started."""

from pathlib import Path
from types import TracebackType
from typing import Self

import aiosqlite
from pydantic import TypeAdapter

from lekas.core.schedules import Schedule

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schedules (
    schedule_id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    next_fire_at REAL,
    body TEXT NOT NULL
);
"""

_BODY_ROW = TypeAdapter(tuple[str])


class ScheduleStore:
    """The schedules table of the LEKAS database."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._db: aiosqlite.Connection | None = None

    async def __aenter__(self) -> Self:
        self._db = await aiosqlite.connect(self._path)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(_SCHEMA)
        await self._db.commit()
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._open().close()

    def _open(self) -> aiosqlite.Connection:
        if self._db is None:
            message = f"ScheduleStore({self._path}) is used outside `async with`"
            raise RuntimeError(message)
        return self._db

    async def add(self, schedule: Schedule) -> None:
        """Record a new schedule; an id that exists already raises."""
        db = self._open()
        row = (schedule.schedule_id, schedule.created_at, schedule.next_fire_at, schedule.model_dump_json())
        await db.execute("INSERT INTO schedules VALUES (?, ?, ?, ?)", row)
        await db.commit()

    async def replace(self, schedule: Schedule) -> None:
        """Save a changed schedule (after a fire); raise when there is no such schedule."""
        db = self._open()
        cursor = await db.execute(
            "UPDATE schedules SET next_fire_at = ?, body = ? WHERE schedule_id = ?",
            (schedule.next_fire_at, schedule.model_dump_json(), schedule.schedule_id),
        )
        await db.commit()
        if cursor.rowcount != 1:
            message = f"replace: no schedule {schedule.schedule_id} in the store"
            raise LookupError(message)

    async def _select(self, tail: str, params: tuple[float | str, ...]) -> list[Schedule]:
        async with self._open().execute(f"SELECT body FROM schedules {tail}", params) as cursor:  # noqa: S608
            rows = await cursor.fetchall()
        return [Schedule.model_validate_json(_BODY_ROW.validate_python(tuple(row))[0]) for row in rows]

    async def get(self, schedule_id: str) -> Schedule | None:
        """One schedule, or None when there is no such schedule."""
        found = await self._select("WHERE schedule_id = ?", (schedule_id,))
        return found[0] if found else None

    async def list_all(self) -> list[Schedule]:
        """Every schedule, oldest first."""
        return await self._select("ORDER BY created_at, schedule_id", ())

    async def due(self, now: float) -> list[Schedule]:
        """The schedules whose fire time has come by `now`, the longest overdue first."""
        return await self._select("WHERE next_fire_at <= ? ORDER BY next_fire_at, schedule_id", (now,))

    async def delete(self, schedule_id: str) -> bool:
        """Remove a schedule; False when there was none."""
        db = self._open()
        cursor = await db.execute("DELETE FROM schedules WHERE schedule_id = ?", (schedule_id,))
        await db.commit()
        return cursor.rowcount == 1
