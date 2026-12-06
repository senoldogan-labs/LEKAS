"""The memory tools over a real store: what the model sends is what is stored, with provenance and honest answers."""

import re
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from lekas.memory.tools import MemoryTool, memory_tools
from lekas.store.memory import MemoryStore

NOON = 1_796_558_400.0  # 2026-12-06


def text_of(result: dict[str, object]) -> str:
    content = result["content"]
    assert isinstance(content, list)
    [block] = content  # pyright: ignore[reportUnknownVariableType]
    assert isinstance(block, dict)
    return str(block["text"])  # pyright: ignore[reportUnknownArgumentType]


async def call(tools: list[MemoryTool], name: str, args: dict[str, object]) -> str:
    tool = next(t for t in tools if t.name == name)
    return text_of(await tool.handler(args))


@pytest.fixture
async def tools(tmp_path: Path) -> AsyncIterator[list[MemoryTool]]:
    async with MemoryStore(tmp_path / "lekas.sqlite3") as store:
        yield memory_tools(store, "0123456789abcdef", lambda: NOON)


@pytest.mark.anyio
async def test_a_saved_memory_is_found_with_its_provenance(tools: list[MemoryTool]) -> None:
    saved = await call(tools, "memory_save", {"topic": "şehir", "text": "İzmir'de yaşıyor", "origin": "owner_said"})
    assert saved.startswith("Saved.\n")
    found = await call(tools, "memory_search", {"query": "izmir"})
    assert found.endswith("şehir: İzmir'de yaşıyor (owner_said, run 01234567, 2026-12-06)")


@pytest.mark.anyio
async def test_a_guess_does_not_replace_the_owner_and_the_answer_says_so(tools: list[MemoryTool]) -> None:
    await call(tools, "memory_save", {"topic": "şehir", "text": "İzmir'de yaşıyor", "origin": "owner_said"})
    answer = await call(
        tools, "memory_save", {"topic": "şehir", "text": "Ankara'da yaşıyor", "origin": "inferred", "confidence": 0.6}
    )
    assert answer.startswith("Not saved")
    assert "İzmir'de yaşıyor" in answer
    assert await call(tools, "memory_search", {"query": "ankara"}) == "No memory matches."


@pytest.mark.anyio
async def test_forget_deletes_by_the_printed_id(tools: list[MemoryTool]) -> None:
    await call(tools, "memory_save", {"topic": "kahve", "text": "Sade kahve", "origin": "inferred", "confidence": 0.8})
    line = await call(tools, "memory_search", {"query": "kahve"})
    found = re.match(r"\[([0-9a-f]{32})\] ", line)
    assert found is not None
    assert "inferred 0.80" in line
    assert await call(tools, "memory_forget", {"memory_id": found.group(1)}) == "Forgotten."
    assert await call(tools, "memory_forget", {"memory_id": found.group(1)}) == f"No memory with id {found.group(1)}."


@pytest.mark.anyio
async def test_a_guess_without_a_confidence_is_refused(tools: list[MemoryTool]) -> None:
    with pytest.raises(ValidationError, match="needs a confidence"):
        await call(tools, "memory_save", {"topic": "kahve", "text": "Sade kahve", "origin": "inferred"})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
