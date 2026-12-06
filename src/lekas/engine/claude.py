"""Run a prompt on Claude Code through the Agent SDK and stream LEKAS run events.

The SDK bundles a pinned Claude Code CLI, so upgrading the `claude-agent-sdk` package is the only way the CLI changes;
such an upgrade is its own PR. Runs bill the owner's Claude plan: an inherited ANTHROPIC_API_KEY is blanked so the
CLI never switches to per-token billing, and `setting_sources=[]` keeps the owner's own ~/.claude settings, hooks and
CLAUDE.md files out of LEKAS's runs. Tool search is off: with it the CLI shows LEKAS's MCP tools by name only, and the
model guessed their arguments wrong on the first call of every live run (one lost turn each); the dozen schemas cost
little next to that.

The owner can steer a run while it works. The prompt goes to the SDK as streaming input: an async iterable whose
messages `Query.stream_input` (claude_agent_sdk/_internal/query.py) writes to the CLI's stdin the moment it yields
them, with no wait for the turn to end. Claude Code takes a message that arrives mid-turn into the turn under way as a
queued command, at its next step; it does not interrupt (only the `interrupt` control request does). With
`--replay-user-messages` it echoes each message back by the id we gave it: that is when `steered` is recorded, and a
result's `user_message_uuids` says the same. A message that lands after the turn's last step gets a turn and result.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator
from pathlib import Path
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, McpServerConfig, Message, ResultMessage, UserMessage, query

from lekas.core.batching import TEXT_BATCH_BYTES, TEXT_WINDOW_SECONDS, TextBatcher
from lekas.core.instructions import INSTRUCTIONS
from lekas.core.runs import THINKING_STATUS, RunEvent, StatusEvent
from lekas.core.status import StatusTracker
from lekas.engine.inbox import Inbox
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
        extra_args={"replay-user-messages": None},  # the echo that tells us the agent took a steering message in
    )


class SdkQuery(Protocol):
    """The SDK's `query`, as the engine uses it: streaming input in, messages out."""

    def __call__(
        self, *, prompt: AsyncIterable[dict[str, object]], options: ClaudeAgentOptions
    ) -> AsyncIterator[Message]: ...


def _user_message(message_id: str, text: str) -> dict[str, object]:
    return {
        "type": "user",
        "uuid": message_id,
        "session_id": "",
        "message": {"role": "user", "content": text},
        "parent_tool_use_id": None,
    }


async def _input(prompt: str, inbox: Inbox) -> AsyncIterator[dict[str, object]]:
    """The prompt, then each message the owner puts in the inbox, until the inbox closes."""
    yield _user_message(str(uuid.uuid4()), prompt)
    while (steer := await inbox.next()) is not None:
        yield _user_message(steer.message_id, steer.text)


def _taken_in(message: Message, inbox: Inbox) -> list[RunEvent]:
    """`steered` events for the owner's messages this SDK message reports as taken in."""
    if isinstance(message, UserMessage) and message.uuid is not None:
        return list(inbox.taken([message.uuid]))
    if isinstance(message, ResultMessage):
        return list(inbox.taken(message.user_message_uuids or []))
    return []


def _is_last_result(message: Message, inbox: Inbox) -> bool:
    """An error result ends the run; a success does too, unless a message is still owed a turn of its own."""
    return isinstance(message, ResultMessage) and (message.is_error or not inbox.awaiting_turn())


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


def _step(message: Message, inbox: Inbox, status: StatusTracker, batcher: TextBatcher) -> tuple[list[RunEvent], bool]:
    """The events one SDK message stands for, and whether it is the run's last.

    A success result that leaves a steering message owed a turn of its own is not shown: the run goes on.
    """
    now = time.monotonic()
    steered = [out for event in _taken_in(message, inbox) for out in batcher.push(event, now)]
    last = _is_last_result(message, inbox)
    if isinstance(message, ResultMessage) and not last:
        return steered, False
    if last:
        inbox.close()  # before the next await: nothing more may be written to a run that is ending
    return [*steered, *_batched(message, status, batcher)], last


async def _close(messages: AsyncIterator[Message], pending: asyncio.Task[Message | None] | None, inbox: Inbox) -> None:
    """End the run's input and the SDK: the CLI stays up with its input open until the SDK is closed."""
    inbox.close()
    if pending is not None and not pending.done():
        pending.cancel()
        await asyncio.wait({pending})  # the cancellation reaches the SDK's own cleanup
    if isinstance(messages, AsyncGenerator):
        await messages.aclose()


async def run_events(messages: AsyncIterator[Message], inbox: Inbox) -> AsyncIterator[RunEvent]:
    """The run's events for a stream of SDK messages: the status line, then batched text, tools and the result.

    Text deltas are batched (`TextBatcher`): when text waits and no message arrives, the wait ends at the batch's
    deadline, so a pause in the model never holds text back. Messages the owner put in `inbox` are recorded as
    `steered` when the agent takes them in; a success result that leaves one owed a turn does not end the run.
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
            events, last = _step(message, inbox, status, batcher)
            for event in events:
                yield event
            if last:
                break
        for event in batcher.flush(time.monotonic()):
            yield event
    finally:
        await _close(messages, pending, inbox)


async def run_prompt(
    prompt: str, options: ClaudeAgentOptions, inbox: Inbox, sdk_query: SdkQuery = query
) -> AsyncIterator[RunEvent]:
    """Run one prompt to its end, yielding the status line, answer pieces, tool calls and the final result.

    Messages the owner puts in `inbox` meanwhile reach the agent at its next step; each is recorded as `steered` when
    the agent takes it in. The inbox closes when the run ends; what the agent never took in stays in `leftover()`.
    """
    async for event in run_events(sdk_query(prompt=_input(prompt, inbox), options=options), inbox):
        yield event
