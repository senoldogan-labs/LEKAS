"""The memory tools: save a fact about the owner with its provenance, search what is remembered, forget one.

Each tool validates its arguments with a pydantic model and answers in plain text written for few tokens.
"""

from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol

from claude_agent_sdk import SdkMcpTool
from pydantic import BaseModel

from lekas.core.memory import (
    ForgetInput,
    Memory,
    MemoryDraft,
    SaveInput,
    SaveOutcome,
    SearchInput,
    draft_of,
    save_answer,
    search_answer,
)

type ToolArgs = Mapping[str, object]
type ToolResult = dict[str, object]
type MemoryTool = SdkMcpTool[ToolArgs]

SAVE_HELP = (
    "Remember one lasting fact about the owner under a short topic (one memory per topic; a new fact on a topic "
    "replaces the old). origin owner_said only when the owner wrote it or asked you to remember it; otherwise "
    "inferred with a confidence from 0 to 1. A guess never replaces what the owner said; the answer then says kept."
)
SEARCH_HELP = (
    "Look up what is remembered about the owner, in Turkish or English, before asking them something you may "
    "already know. Each line shows the memory's id, topic, text and where it came from."
)
FORGET_HELP = "Forget one memory by the id memory_search printed. Do this when the owner asks, or a fact is stale."


class MemoryBook(Protocol):
    """What the tools need from a memory store (lekas.store.memory.MemoryStore fits)."""

    async def save(self, draft: MemoryDraft) -> SaveOutcome:
        """Store a memory under its topic."""
        ...

    async def search(self, query: str, limit: int) -> list[Memory]:
        """The best matches for free text, best first."""
        ...

    async def forget(self, memory_id: str) -> bool:
        """Delete one memory; False when there is none."""
        ...


def text_result(text: str) -> ToolResult:
    """A tool's answer as MCP content."""
    return {"content": [{"type": "text", "text": text}]}


def make_tool[M: BaseModel](
    name: str, help_text: str, model: type[M], run: Callable[[M], Awaitable[ToolResult]]
) -> MemoryTool:
    """An SDK tool whose arguments are checked against ``model`` and whose answer is ``run``'s."""

    async def handler(args: ToolArgs) -> ToolResult:
        return await run(model.model_validate(dict(args)))

    return SdkMcpTool(name=name, description=help_text, input_schema=model.model_json_schema(), handler=handler)


def memory_tools(store: MemoryBook, run_id: str, clock: Callable[[], float]) -> list[MemoryTool]:
    """The memory tools for one run: what it saves is stamped with `run_id` and the time `clock` gives."""

    async def save(args: SaveInput) -> ToolResult:
        return text_result(save_answer(await store.save(draft_of(args, run_id, clock()))))

    async def search(args: SearchInput) -> ToolResult:
        return text_result(search_answer(await store.search(args.query, args.limit)))

    async def forget(args: ForgetInput) -> ToolResult:
        gone = await store.forget(args.memory_id)
        return text_result("Forgotten." if gone else f"No memory with id {args.memory_id}.")

    return [
        make_tool("memory_forget", FORGET_HELP, ForgetInput, forget),
        make_tool("memory_save", SAVE_HELP, SaveInput, save),
        make_tool("memory_search", SEARCH_HELP, SearchInput, search),
    ]
