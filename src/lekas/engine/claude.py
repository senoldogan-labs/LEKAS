"""Run a prompt on Claude Code through the Agent SDK and stream LEKAS run events.

The SDK bundles a pinned Claude Code CLI, so upgrading the `claude-agent-sdk` package is the only way the CLI changes;
such an upgrade is its own PR. Runs bill the owner's Claude plan: an inherited ANTHROPIC_API_KEY is blanked so the
CLI never switches to per-token billing, and `setting_sources=[]` keeps the owner's own ~/.claude settings, hooks and
CLAUDE.md files out of LEKAS's runs. Tool search is off: with it the CLI shows LEKAS's MCP tools by name only, and the
model guessed their arguments wrong on the first call of every live run (one lost turn each); the dozen schemas cost
little next to that.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, McpServerConfig, Message, query

from lekas.core.batching import TEXT_BATCH_BYTES, TEXT_WINDOW_SECONDS, TextBatcher
from lekas.core.instructions import INSTRUCTIONS
from lekas.core.runs import THINKING_STATUS, RunEvent, StatusEvent
from lekas.core.status import StatusTracker
from lekas.engine.translate import run_events_of

BUILT_IN_TOOLS = ("Bash", "Read", "Edit", "Write", "Grep", "Glob", "WebSearch", "WebFetch", "Task", "TodoWrite")


def engine_options(
    workdir: Path,
    model: str,
    servers: dict[str, McpServerConfig],
    extra_tools: list[str],
) -> ClaudeAgentOptions:
    """Options for one LEKAS run: built-in tools plus LEKAS's own MCP tools, all allowed (only payments ask)."""
    return ClaudeAgentOptions(
        model=model,
        system_prompt=INSTRUCTIONS,
        cwd=workdir,
        setting_sources=[],
        include_partial_messages=True,
        mcp_servers=servers,
        allowed_tools=[*BUILT_IN_TOOLS, *extra_tools],
        permission_mode="bypassPermissions",
        env={"ANTHROPIC_API_KEY": "", "ENABLE_TOOL_SEARCH": "false"},  # see the module docstring
    )


async def _next(messages: AsyncIterator[Message]) -> Message | None:
    return await anext(messages, None)


async def _wait_for(pending: asyncio.Task[Message | None], batcher: TextBatcher) -> list[RunEvent]:
    """Wait for the next message, but no longer than the waiting text may be held; the text that is due, if any."""
    due = batcher.due_at()
    await asyncio.wait({pending}, timeout=None if due is None else max(0.0, due - time.monotonic()))
    return [] if pending.done() else batcher.flush(time.monotonic())


def _text_before_failure(pending: asyncio.Task[Message | None], batcher: TextBatcher) -> list[RunEvent]:
    """The waiting text when the SDK stream failed: what the model wrote before the failure is kept."""
    return [] if pending.exception() is None else batcher.flush(time.monotonic())


def _batched(message: Message, status: StatusTracker, batcher: TextBatcher) -> list[RunEvent]:
    return [out for event in run_events_of(message, status) for out in batcher.push(event, time.monotonic())]


async def run_events(messages: AsyncIterator[Message]) -> AsyncIterator[RunEvent]:
    """The run's events for a stream of SDK messages: the status line, then batched text, tools and the result.

    Text deltas are batched (`TextBatcher`): when text waits and no message arrives, the wait ends at the batch's
    deadline, so a pause in the model never holds text back.
    """
    batcher = TextBatcher(TEXT_WINDOW_SECONDS, TEXT_BATCH_BYTES)
    status = StatusTracker()
    pending: asyncio.Task[Message | None] | None = None
    yield StatusEvent(kind="status", text=THINKING_STATUS)
    try:
        while True:
            pending = asyncio.create_task(_next(messages))
            while not pending.done():
                for event in await _wait_for(pending, batcher):
                    yield event
            for event in _text_before_failure(pending, batcher):
                yield event
            message = pending.result()
            if message is None:
                break
            for event in _batched(message, status, batcher):
                yield event
        for event in batcher.flush(time.monotonic()):
            yield event
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            await asyncio.wait({pending})  # the cancellation reaches the SDK's own cleanup


async def run_prompt(prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[RunEvent]:
    """Run one prompt to its end, yielding the status line, answer pieces, tool calls and the final result."""
    async for event in run_events(query(prompt=prompt, options=options)):
        yield event
