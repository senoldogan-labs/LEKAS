"""Memories in a real SQLite file: provenance round-trips, search is full-text, inferred never beats the owner."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from lekas.core.memory import MemoryDraft, Origin
from lekas.store.memory import MemoryStore
from lekas.store.runs import RunStore


def draft(topic: str, text: str, origin: Origin, run_id: str = "run-1") -> MemoryDraft:
    confidence = 0.7 if origin == "inferred" else None
    return MemoryDraft(topic=topic, text=text, origin=origin, confidence=confidence, run_id=run_id, created_at=100.0)


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[MemoryStore]:
    async with MemoryStore(tmp_path / "lekas.sqlite3") as opened:
        yield opened


@pytest.mark.anyio
async def test_a_memory_keeps_its_provenance_and_survives_a_reopen(tmp_path: Path) -> None:
    path = tmp_path / "lekas.sqlite3"
    async with MemoryStore(path) as store:
        saved = await store.save(draft("kahve", "Sade filtre kahve içer", "inferred", "run-7"))
    async with RunStore(path) as runs, MemoryStore(path) as store:  # one database file for runs and memories
        await runs.create("run-8", "selam", 1.0)
        [found] = await store.recent(10)
    assert saved.status == "saved"
    assert (found.run_id, found.created_at, found.origin, found.confidence) == ("run-7", 100.0, "inferred", 0.7)


@pytest.mark.anyio
async def test_search_matches_turkish_and_english_without_diacritics_or_suffixes(store: MemoryStore) -> None:
    await store.save(draft("şehir", "İzmir'de yaşıyor", "owner_said"))
    await store.save(draft("drink", "Likes black coffee in the morning", "inferred"))
    assert [m.topic for m in await store.search("izmir", 5)] == ["şehir"]
    assert [m.topic for m in await store.search("IZMIR'DEN", 5)] == ["şehir"]
    assert [m.topic for m in await store.search("yasiyor", 5)] == ["şehir"]
    assert [m.topic for m in await store.search("what coffee does he like?", 5)] == ["drink"]
    assert await store.search("tokyo", 5) == []
    assert await store.search("?", 5) == []


@pytest.mark.anyio
async def test_an_inferred_memory_never_overwrites_one_the_owner_said(store: MemoryStore) -> None:
    owner = await store.save(draft("Şehir", "İzmir'de yaşıyor", "owner_said"))
    guess = await store.save(draft("sehir", "Ankara'da yaşıyor", "inferred", "run-2"))
    assert (guess.status, guess.memory) == ("kept", owner.memory)
    assert [m.text for m in await store.search("ankara", 5)] == []

    moved = await store.save(draft("sehir", "İstanbul'a taşındı", "owner_said", "run-3"))
    assert moved.status == "replaced"
    assert [m.text for m in await store.recent(10)] == ["İstanbul'a taşındı"]
    assert await store.search("izmir", 5) == []


@pytest.mark.anyio
async def test_inferred_replaces_inferred_and_the_owner_replaces_a_guess(store: MemoryStore) -> None:
    await store.save(draft("kahve", "Çay sever", "inferred"))
    second = await store.save(draft("kahve", "Kahve sever", "inferred", "run-2"))
    third = await store.save(draft("kahve", "Sade kahve sever", "owner_said", "run-3"))
    assert (second.status, third.status) == ("replaced", "replaced")
    assert [(m.text, m.origin) for m in await store.recent(10)] == [("Sade kahve sever", "owner_said")]


@pytest.mark.anyio
async def test_forget_removes_a_memory_from_the_list_and_from_search(store: MemoryStore) -> None:
    saved = await store.save(draft("kahve", "Sade kahve sever", "owner_said"))
    assert await store.forget(saved.memory.memory_id)
    assert not await store.forget(saved.memory.memory_id)
    assert await store.recent(10) == []
    assert await store.search("kahve", 5) == []


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
