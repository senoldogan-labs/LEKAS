"""Memories in SQLite, with full-text search: the memory tables share the LEKAS database file with the runs."""

import asyncio
import uuid
from pathlib import Path
from types import TracebackType
from typing import Self

import aiosqlite
from pydantic import TypeAdapter

from lekas.core.memory import (
    Memory,
    MemoryDraft,
    Origin,
    SaveOutcome,
    decide_save,
    match_query,
    search_text,
    stored_memory,
    topic_key,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    memory_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    topic_key TEXT NOT NULL UNIQUE,
    text TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('owner_said', 'inferred')),
    confidence REAL,
    run_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    CHECK ((origin = 'owner_said') = (confidence IS NULL))
);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(search_text);
"""

_ROW = TypeAdapter(tuple[str, str, str, Origin, float | None, str, float])


class MemoryStore:
    """The memories table and its full-text index in the LEKAS database."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._db: aiosqlite.Connection | None = None
        self._writing = asyncio.Lock()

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
            message = f"MemoryStore({self._path}) is used outside `async with`"
            raise RuntimeError(message)
        return self._db

    async def save(self, draft: MemoryDraft) -> SaveOutcome:
        """Store a memory under its topic. An inferred memory never replaces one the owner said: the owner's stays."""
        key = topic_key(draft.topic)
        async with self._writing:
            existing = await self._under(key)
            status = decide_save(existing, draft)
            if existing is not None and status == "kept":
                return SaveOutcome(status=status, memory=existing)
            stored = stored_memory(draft, uuid.uuid4().hex)
            await self._write(key, stored)
        return SaveOutcome(status=status, memory=stored)

    async def _write(self, key: str, memory: Memory) -> None:
        db = self._open()
        try:
            await db.execute(
                "DELETE FROM memory_fts WHERE rowid IN (SELECT rowid FROM memories WHERE topic_key = ?)", (key,)
            )
            await db.execute("DELETE FROM memories WHERE topic_key = ?", (key,))
            await db.execute(
                "INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    memory.memory_id,
                    memory.topic,
                    key,
                    memory.text,
                    memory.origin,
                    memory.confidence,
                    memory.run_id,
                    memory.created_at,
                ),
            )
            await db.execute(
                "INSERT INTO memory_fts(rowid, search_text) VALUES (last_insert_rowid(), ?)",
                (search_text(memory.topic, memory.text),),
            )
            await db.commit()
        except Exception:
            await db.rollback()
            raise

    async def _under(self, key: str) -> Memory | None:
        query = (
            "SELECT m.memory_id, m.topic, m.text, m.origin, m.confidence, m.run_id, m.created_at "
            "FROM memories m WHERE m.topic_key = ?"
        )
        async with self._open().execute(query, (key,)) as cursor:
            row = await cursor.fetchone()
        return None if row is None else _memory(row)

    async def search(self, query: str, limit: int) -> list[Memory]:
        """The best matches for free text, best first; Turkish and English match with or without diacritics."""
        match = match_query(query)
        if match is None:
            return []
        sql = (
            "SELECT m.memory_id, m.topic, m.text, m.origin, m.confidence, m.run_id, m.created_at "
            "FROM memory_fts JOIN memories m ON m.rowid = memory_fts.rowid "
            "WHERE memory_fts MATCH ? ORDER BY memory_fts.rank, m.created_at DESC LIMIT ?"
        )
        async with self._open().execute(sql, (match, limit)) as cursor:
            rows = await cursor.fetchall()
        return [_memory(row) for row in rows]

    async def recent(self, limit: int) -> list[Memory]:
        """The newest memories first."""
        query = (
            "SELECT m.memory_id, m.topic, m.text, m.origin, m.confidence, m.run_id, m.created_at "
            "FROM memories m ORDER BY m.created_at DESC LIMIT ?"
        )
        async with self._open().execute(query, (limit,)) as cursor:
            rows = await cursor.fetchall()
        return [_memory(row) for row in rows]

    async def forget(self, memory_id: str) -> bool:
        """Delete one memory; False when there is no such memory."""
        db = self._open()
        async with self._writing:
            await db.execute(
                "DELETE FROM memory_fts WHERE rowid IN (SELECT rowid FROM memories WHERE memory_id = ?)", (memory_id,)
            )
            cursor = await db.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
            await db.commit()
            return cursor.rowcount > 0


def _memory(row: aiosqlite.Row) -> Memory:
    memory_id, topic, text, origin, confidence, run_id, created_at = _ROW.validate_python(tuple(row))
    return Memory(
        memory_id=memory_id,
        topic=topic,
        text=text,
        origin=origin,
        confidence=confidence,
        run_id=run_id,
        created_at=created_at,
    )
