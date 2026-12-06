"""GET /memory and DELETE /memory/{id} over the real ASGI app and a real SQLite file."""

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter

from lekas.core.memory import Memory, MemoryDraft
from lekas.server.memory_routes import memory_router
from lekas.store.memory import MemoryStore

_MEMORIES = TypeAdapter(list[Memory])


def client_for(database: Path) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(memory_router(database))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://lekas.test")


@pytest.mark.anyio
async def test_list_search_and_delete_a_memory(tmp_path: Path) -> None:
    database = tmp_path / "lekas.sqlite3"
    async with MemoryStore(database) as store:
        await store.save(
            MemoryDraft(
                topic="şehir", text="İzmir'de yaşıyor", origin="owner_said", confidence=None, run_id="r1", created_at=5
            )
        )
        await store.save(
            MemoryDraft(topic="kahve", text="Sade kahve", origin="inferred", confidence=0.8, run_id="r2", created_at=9)
        )
    async with client_for(database) as client:
        everything = _MEMORIES.validate_json((await client.get("/memory")).text)
        found = _MEMORIES.validate_json((await client.get("/memory", params={"q": "IZMIR"})).text)
        deleted = await client.delete(f"/memory/{found[0].memory_id}")
        again = await client.delete(f"/memory/{found[0].memory_id}")
        left = _MEMORIES.validate_json((await client.get("/memory")).text)
    assert [m.topic for m in everything] == ["kahve", "şehir"]
    assert [(m.topic, m.origin, m.run_id) for m in found] == [("şehir", "owner_said", "r1")]
    assert (deleted.status_code, again.status_code) == (204, 404)
    assert [m.topic for m in left] == ["kahve"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
