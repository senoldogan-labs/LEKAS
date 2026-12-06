"""Run records in SQLite: every run, and every event it streamed, so a client can replay or resume it."""

import asyncio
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
CREATE TABLE IF NOT EXISTS run_revisions (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    revision INTEGER NOT NULL UNIQUE
);
"""

# One statement, so a revision is taken and given to its run at once: revisions are unique and rise in write order.
_BUMP = """
INSERT INTO run_revisions (run_id, revision)
VALUES (?, (SELECT COALESCE(MAX(revision), 0) + 1 FROM run_revisions))
ON CONFLICT (run_id) DO UPDATE SET revision = excluded.revision
"""
_SUMMARIES = """
SELECT r.run_id, r.prompt, r.started_at, r.state, v.revision
FROM runs r JOIN run_revisions v ON v.run_id = r.run_id
"""

KEY_LIFETIME_SECONDS = 24 * 60 * 60  # a client's Idempotency-Key names its run this long

_EVENT = TypeAdapter[RunEvent](RunEvent)
_EVENT_ROW = TypeAdapter(tuple[int, str])
_ID_ROW = TypeAdapter(tuple[str])
_SEQ_ROW = TypeAdapter(tuple[int])
_SUMMARY_ROW = TypeAdapter(tuple[str, str, float, RunState, int])


class RunStore:
    """The runs table and the run_events table of the LEKAS database."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._db: aiosqlite.Connection | None = None
        # One connection sees its own uncommitted rows, so a read between a write's statements would hand a follower
        # an event the store may still lose. Writes and reads take turns on this lock: a read sees only whole writes.
        self._transaction = asyncio.Lock()

    async def __aenter__(self) -> Self:
        self._db = await aiosqlite.connect(self._path)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(_SCHEMA)
        await self._number_unrevised_runs()
        await self._prune_keys(time.time())
        await self._db.commit()
        await self._interrupt_running()
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._open().close()

    async def _number_unrevised_runs(self) -> None:
        """Give runs recorded before revisions existed a revision each, oldest first, after the existing ones."""
        db = self._open()
        query = "SELECT COALESCE(MAX(revision), 0) FROM run_revisions"
        async with db.execute(query) as cursor:
            row = await cursor.fetchone()
        if row is None:
            message = f"no row from {query!r}"
            raise RuntimeError(message)
        numbering = (
            "INSERT INTO run_revisions (run_id, revision) "
            "SELECT run_id, ? + ROW_NUMBER() OVER (ORDER BY started_at, run_id) FROM runs "
            "WHERE run_id NOT IN (SELECT run_id FROM run_revisions)"
        )
        await db.execute(numbering, (_SEQ_ROW.validate_python(tuple(row))[0],))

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
        async with self._transaction:
            await db.execute("INSERT INTO runs VALUES (?, ?, ?, 'running')", (run_id, prompt, started_at))
            await db.execute(_BUMP, (run_id,))
            await db.commit()

    async def create_once(self, key: str, run_id: str, prompt: str, started_at: float) -> str:
        """Record a new run under an Idempotency-Key, unless the key (younger than 24 h) already names one.

        Returns the run id the key names: `run_id` when it created the run, the first run's id otherwise. The lookup
        and the insert are one transaction.
        """
        db = self._open()
        async with self._transaction:
            await self._prune_keys(started_at)
            async with db.execute("SELECT run_id FROM idempotency_keys WHERE key = ?", (key,)) as cursor:
                row = await cursor.fetchone()
            if row is not None:
                await db.commit()
                return _ID_ROW.validate_python(tuple(row))[0]
            await db.execute("INSERT INTO runs VALUES (?, ?, ?, 'running')", (run_id, prompt, started_at))
            await db.execute("INSERT INTO idempotency_keys VALUES (?, ?, ?)", (key, run_id, started_at))
            await db.execute(_BUMP, (run_id,))
            await db.commit()
        return run_id

    async def _prune_keys(self, now: float) -> None:
        await self._open().execute("DELETE FROM idempotency_keys WHERE created_at < ?", (now - KEY_LIFETIME_SECONDS,))

    async def append(self, run_id: str, numbered: NumberedEvent, state: RunState | None) -> None:
        """Record one event of a run, and the run's new state when the event ends it."""
        db = self._open()
        body = _EVENT.dump_json(numbered.event).decode()
        async with self._transaction:
            await db.execute("INSERT INTO run_events VALUES (?, ?, ?)", (run_id, numbered.seq, body))
            if state is not None:
                await db.execute("UPDATE runs SET state = ? WHERE run_id = ?", (state, run_id))
                await db.execute(_BUMP, (run_id,))
            await db.commit()

    async def _read(self, query: str, params: tuple[str | int, ...]) -> list[aiosqlite.Row]:
        async with self._transaction, self._open().execute(query, params) as cursor:
            return list(await cursor.fetchall())

    async def next_seq(self, run_id: str) -> int:
        """The place the next event of a run takes."""
        query = "SELECT COALESCE(MAX(seq) + 1, 0) FROM run_events WHERE run_id = ?"
        rows = await self._read(query, (run_id,))
        if not rows:
            message = f"no row from {query!r} for run {run_id}"
            raise RuntimeError(message)
        return _SEQ_ROW.validate_python(tuple(rows[0]))[0]

    async def last_seq(self, run_id: str) -> int:
        """The place of a run's newest event (its high-water mark), or -1 when it has none yet."""
        return await self.next_seq(run_id) - 1

    async def events(self, run_id: str, after: int, limit: int) -> list[NumberedEvent]:
        """At most `limit` of a run's events with a place greater than `after`, in order (the primary key's index)."""
        query = "SELECT seq, body FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq LIMIT ?"
        rows = await self._read(query, (run_id, after, limit))
        pairs = [_EVENT_ROW.validate_python(tuple(row)) for row in rows]
        return [NumberedEvent(seq=seq, event=_EVENT.validate_json(body)) for seq, body in pairs]

    async def summary(self, run_id: str) -> RunSummary | None:
        """One run, or None when there is no such run."""
        query = f"{_SUMMARIES} WHERE r.run_id = ?"
        rows = await self._read(query, (run_id,))
        return _summary(rows[0]) if rows else None

    async def recent(self, limit: int) -> list[RunSummary]:
        """The newest runs first."""
        query = f"{_SUMMARIES} ORDER BY r.started_at DESC LIMIT ?"
        return [_summary(row) for row in await self._read(query, (limit,))]

    async def changes_after(self, revision: int, limit: int) -> list[RunSummary]:
        """At most `limit` runs changed after `revision`, each once with its newest summary, oldest change first."""
        query = f"{_SUMMARIES} WHERE v.revision > ? ORDER BY v.revision LIMIT ?"
        return [_summary(row) for row in await self._read(query, (revision, limit))]


def _summary(row: aiosqlite.Row) -> RunSummary:
    run_id, prompt, started_at, state, revision = _SUMMARY_ROW.validate_python(tuple(row))
    return RunSummary(run_id=run_id, prompt=prompt, started_at=started_at, state=state, revision=revision)
