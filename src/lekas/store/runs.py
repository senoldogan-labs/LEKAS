"""Run records in SQLite: every run, and every event it streamed, so a client can replay or resume it."""

from pathlib import Path
from types import TracebackType
from typing import Self

import aiosqlite
from pydantic import TypeAdapter

from lekas.core.runs import NumberedEvent, RunEvent, RunState, RunSummary

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    prompt TEXT NOT NULL,
    started_at REAL NOT NULL,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    seq INTEGER NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""

_EVENT = TypeAdapter[RunEvent](RunEvent)
_EVENT_ROW = TypeAdapter(tuple[int, str])
_SUMMARY_ROW = TypeAdapter(tuple[str, str, float, RunState])


class RunStore:
    """The runs table and the run_events table of the LEKAS database."""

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
            message = f"RunStore({self._path}) is used outside `async with`"
            raise RuntimeError(message)
        return self._db

    async def create(self, run_id: str, prompt: str, started_at: float) -> None:
        """Record a new run as running."""
        db = self._open()
        await db.execute("INSERT INTO runs VALUES (?, ?, ?, 'running')", (run_id, prompt, started_at))
        await db.commit()

    async def append(self, run_id: str, numbered: NumberedEvent, state: RunState | None) -> None:
        """Record one event of a run, and the run's new state when the event ends it."""
        db = self._open()
        body = _EVENT.dump_json(numbered.event).decode()
        await db.execute("INSERT INTO run_events VALUES (?, ?, ?)", (run_id, numbered.seq, body))
        if state is not None:
            await db.execute("UPDATE runs SET state = ? WHERE run_id = ?", (state, run_id))
        await db.commit()

    async def events(self, run_id: str, after: int) -> list[NumberedEvent]:
        """A run's events with a place greater than `after`, in order."""
        query = "SELECT seq, body FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq"
        async with self._open().execute(query, (run_id, after)) as cursor:
            rows = await cursor.fetchall()
        pairs = [_EVENT_ROW.validate_python(tuple(row)) for row in rows]
        return [NumberedEvent(seq=seq, event=_EVENT.validate_json(body)) for seq, body in pairs]

    async def summary(self, run_id: str) -> RunSummary | None:
        """One run, or None when there is no such run."""
        query = "SELECT run_id, prompt, started_at, state FROM runs WHERE run_id = ?"
        async with self._open().execute(query, (run_id,)) as cursor:
            row = await cursor.fetchone()
        return None if row is None else _summary(row)

    async def recent(self, limit: int) -> list[RunSummary]:
        """The newest runs first."""
        query = "SELECT run_id, prompt, started_at, state FROM runs ORDER BY started_at DESC LIMIT ?"
        async with self._open().execute(query, (limit,)) as cursor:
            rows = await cursor.fetchall()
        return [_summary(row) for row in rows]


def _summary(row: aiosqlite.Row) -> RunSummary:
    run_id, prompt, started_at, state = _SUMMARY_ROW.validate_python(tuple(row))
    return RunSummary(run_id=run_id, prompt=prompt, started_at=started_at, state=state)
