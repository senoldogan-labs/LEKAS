"""Turn the Agent SDK's messages into LEKAS run events. Pure: no I/O, one message in, events out."""

import json
from typing import Literal

from claude_agent_sdk import (
    AssistantMessage,
    Message,
    RateLimitEvent,
    ResultMessage,
    StreamEvent,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from pydantic import BaseModel, ValidationError

from lekas.core.runs import (
    DeltaEvent,
    FinishedEvent,
    LimitEvent,
    RunEvent,
    StatusEvent,
    ToolDoneEvent,
    ToolEvent,
    status_for_tool,
    summarize_input,
)

SUMMARY_LIMIT = 160


class _TextDelta(BaseModel):
    type: Literal["text_delta"]
    text: str


class _DeltaFrame(BaseModel):
    type: Literal["content_block_delta"]
    delta: _TextDelta


def _from_stream(message: StreamEvent) -> list[RunEvent]:
    if message.parent_tool_use_id is not None:
        return []
    try:
        frame = _DeltaFrame.model_validate(message.event)
    except ValidationError:
        return []  # other frame kinds (message_start, tool input deltas, pings) carry no answer text
    return [DeltaEvent(kind="delta", text=frame.delta.text)]


def _from_assistant(message: AssistantMessage) -> list[RunEvent]:
    events: list[RunEvent] = []
    for block in message.content:
        if isinstance(block, ToolUseBlock):
            summary = summarize_input(json.dumps(block.input, ensure_ascii=False), SUMMARY_LIMIT)
            events.append(StatusEvent(kind="status", text=status_for_tool(block.name)))
            events.append(ToolEvent(kind="tool", tool_id=block.id, tool=block.name, summary=summary))
    return events


def _from_user(message: UserMessage) -> list[RunEvent]:
    if isinstance(message.content, str):
        return []
    return [
        ToolDoneEvent(kind="tool_done", tool_id=block.tool_use_id, ok=not block.is_error)
        for block in message.content
        if isinstance(block, ToolResultBlock)
    ]


def _from_result(message: ResultMessage) -> list[RunEvent]:
    finished = FinishedEvent(
        kind="finished",
        ok=not message.is_error,
        answer=message.result or "",
        turns=message.num_turns,
        duration_ms=message.duration_ms,
        cost_usd=message.total_cost_usd,
        session_id=message.session_id,
    )
    return [finished]


def run_events_of(message: Message) -> list[RunEvent]:
    """The run events one SDK message stands for (often none)."""
    if isinstance(message, StreamEvent):
        return _from_stream(message)
    if isinstance(message, AssistantMessage):
        return _from_assistant(message)
    if isinstance(message, UserMessage):
        return _from_user(message)
    if isinstance(message, ResultMessage):
        return _from_result(message)
    if isinstance(message, RateLimitEvent) and message.rate_limit_info.status == "rejected":
        return [LimitEvent(kind="limit", resets_at=message.rate_limit_info.resets_at)]
    return []
