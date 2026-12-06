"""Run records in SQLite: every run, and every event it streamed, so a client can replay or resume it."""

import time
from pathlib import Path
from types import TracebackType
from typing import Self

import aiosqlite
import structlog
from pydantic import TypeAdapter

from lekas.core.runs import NumberedEvent, RunEvent, RunState, RunSummary, interrupted_event

log = structlog.stdlib.get_logger()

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
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idempotency_keys_created_at ON idempotency_keys(created_at);
"""

KEY_LIFETIME_SECONDS = 24 * 60 * 60  # a client's Idempotency-Key names its run this long

_EVENT = TypeAdapter[RunEvent](RunEvent)
_EVENT_ROW = TypeAdapter(tuple[int, str])
_ID_ROW = TypeAdapter(tuple[str])
_SEQ_ROW = TypeAdapter(tuple[int])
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
        await self._prune_keys(time.time())
        await self._db.commit()
        await self._interrupt_running()
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._open().close()

    async def _interrupt_running(self) -> None:
        """Runs still `running` when the store opens belong to a daemon that is gone: record that it cut them."""
        async with self._open().execute("SELECT run_id FROM runs WHERE state = 'running'") as cursor:
            rows = await cursor.fetchall()
        run_ids = [_ID_ROW.validate_python(tuple(row))[0] for row in rows]
        for run_id in run_ids:
            numbered = NumberedEvent(seq=await self.next_seq(run_id), event=interrupted_event())
            await self.append(run_id, numbered, "interrupted")
        if run_ids:
            log.warning("runs_interrupted", count=len(run_ids))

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

    async def create_once(self, key: str, run_id: str, prompt: str, started_at: float) -> str:
        """Record a new run under an Idempotency-Key, unless the key (younger than 24 h) already names one.

        Returns the run id the key names: `run_id` when it created the run, the first run's id otherwise. Callers
        serialize their calls (RunHub does), so the lookup and the insert never interleave.
        """
        db = self._open()
        await self._prune_keys(started_at)
        async with db.execute("SELECT run_id FROM idempotency_keys WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
        if row is not None:
            return _ID_ROW.validate_python(tuple(row))[0]
        await db.execute("INSERT INTO runs VALUES (?, ?, ?, 'running')", (run_id, prompt, started_at))
        await db.execute("INSERT INTO idempotency_keys VALUES (?, ?, ?)", (key, run_id, started_at))
        await db.commit()
        return run_id

    async def _prune_keys(self, now: float) -> None:
        await self._open().execute("DELETE FROM idempotency_keys WHERE created_at < ?", (now - KEY_LIFETIME_SECONDS,))

    async def append(self, run_id: str, numbered: NumberedEvent, state: RunState | None) -> None:
        """Record one event of a run, and the run's new state when the event ends it."""
        db = self._open()
        body = _EVENT.dump_json(numbered.event).decode()
        await db.execute("INSERT INTO run_events VALUES (?, ?, ?)", (run_id, numbered.seq, body))
        if state is not None:
            await db.execute("UPDATE runs SET state = ? WHERE run_id = ?", (state, run_id))
        await db.commit()

    async def next_seq(self, run_id: str) -> int:
        """The place the next event of a run takes."""
        query = "SELECT COALESCE(MAX(seq) + 1, 0) FROM run_events WHERE run_id = ?"
        async with self._open().execute(query, (run_id,)) as cursor:
            row = await cursor.fetchone()
        if row is None:
            message = f"no row from {query!r} for run {run_id}"
            raise RuntimeError(message)
        return _SEQ_ROW.validate_python(tuple(row))[0]

    async def last_seq(self, run_id: str) -> int:
        """The place of a run's newest event (its high-water mark), or -1 when it has none yet."""
        return await self.next_seq(run_id) - 1

    async def events(self, run_id: str, after: int, limit: int) -> list[NumberedEvent]:
        """At most `limit` of a run's events with a place greater than `after`, in order (the primary key's index)."""
        query = "SELECT seq, body FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq LIMIT ?"
        async with self._open().execute(query, (run_id, after, limit)) as cursor:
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
