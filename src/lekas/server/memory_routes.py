"""The memory endpoints: list or search what LEKAS remembers about the owner, and delete one memory."""

from pathlib import Path

from fastapi import APIRouter, HTTPException

from lekas.core.memory import Memory
from lekas.store.memory import MemoryStore


def memory_router(database: Path) -> APIRouter:
    """The /memory endpoints over the memory tables of the LEKAS database file `database`.

    Each request opens the store for itself, so the app needs no lifespan wiring for memory.
    """
    router = APIRouter()

    @router.get("/memory", operation_id="listMemory")
    async def list_memory(q: str | None = None, limit: int = 50) -> list[Memory]:  # pyright: ignore[reportUnusedFunction] -- registered
        async with MemoryStore(database) as store:
            return await store.recent(limit) if q is None else await store.search(q, limit)

    @router.delete("/memory/{memory_id}", operation_id="forgetMemory", status_code=204)
    async def forget_memory(memory_id: str) -> None:  # pyright: ignore[reportUnusedFunction] -- registered
        async with MemoryStore(database) as store:
            if not await store.forget(memory_id):
                raise HTTPException(404, f"no memory {memory_id}")

    return router
