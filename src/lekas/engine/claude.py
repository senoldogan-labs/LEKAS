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

import uuid
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator
from pathlib import Path
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, McpServerConfig, Message, ResultMessage, UserMessage, query

from lekas.core.runs import THINKING_STATUS, RunEvent, StatusEvent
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


async def run_prompt(
    prompt: str, options: ClaudeAgentOptions, inbox: Inbox, sdk_query: SdkQuery = query
) -> AsyncIterator[RunEvent]:
    """Run one prompt to its end, yielding the status line, answer pieces, tool calls and the final result.

    Messages the owner puts in `inbox` meanwhile reach the agent at its next step; each is recorded as `steered` when
    the agent takes it in. The inbox closes when the run ends; what the agent never took in stays in `leftover()`.
    """
    yield StatusEvent(kind="status", text=THINKING_STATUS)
    messages = sdk_query(prompt=_input(prompt, inbox), options=options)
    try:
        async for message in messages:
            for event in _taken_in(message, inbox):
                yield event
            last = _is_last_result(message, inbox)
            if isinstance(message, ResultMessage) and not last:
                continue  # a message that came too late for this turn is owed one of its own
            if last:
                inbox.close()  # before the next await: nothing more may be written to a run that is ending
            for event in run_events_of(message):
                yield event
            if last:
                return
    finally:
        inbox.close()
        if isinstance(messages, AsyncGenerator):
            await messages.aclose()  # the CLI stays up with its input open until the SDK is closed
