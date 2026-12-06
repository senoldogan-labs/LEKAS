"""The owner's hold on a run's browser: while held, the run's browser tools wait before their next action."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace

from pydantic import BaseModel

from lekas.browser.tools import BrowserTool, ToolArgs, ToolResult


class HoldGate:
    """Lets the run's browser actions through, or makes them wait while the owner holds the browser.

    An action that is already running finishes first: `idle` waits for it. The note for the model is handed out once,
    with the first result after the browser is handed back.
    """

    def __init__(self) -> None:
        self._free = asyncio.Event()
        self._free.set()
        self._quiet = asyncio.Event()
        self._quiet.set()
        self._running = 0
        self._note: str | None = None

    @property
    def held(self) -> bool:
        """Whether the owner holds the browser now."""
        return not self._free.is_set()

    def hold(self) -> bool:
        """Make the next actions wait; False when the browser was held already."""
        if self.held:
            return False
        self._free.clear()
        return True

    def release(self, note: str) -> bool:
        """Let the waiting actions go on, and keep `note` for the model; False when the browser was not held."""
        if not self.held:
            return False
        self._note = note
        self._free.set()
        return True

    async def idle(self) -> None:
        """Return once no action is running."""
        await self._quiet.wait()

    @asynccontextmanager
    async def action(self) -> AsyncGenerator[None]:
        """Wait while the browser is held, then count the action as running until it is done."""
        await self._free.wait()
        self._running += 1
        self._quiet.clear()
        try:
            yield
        finally:
            self._running -= 1
            if self._running == 0:
                self._quiet.set()

    def take_note(self) -> str | None:
        """The note for the model after a handback, once; None when there is none."""
        note, self._note = self._note, None
        return note


class _McpResult(BaseModel):
    content: list[dict[str, object]]


def gated(tool: BrowserTool, gate: HoldGate) -> BrowserTool:
    """The tool, waiting for the owner's hold before it acts; the first result after a handback starts with the note."""

    async def handler(args: ToolArgs) -> ToolResult:
        async with gate.action():
            result = await tool.handler(args)
        note = gate.take_note()
        if note is None:
            return result
        return {"content": [{"type": "text", "text": note}, *_McpResult.model_validate(result).content]}

    return replace(tool, handler=handler)
