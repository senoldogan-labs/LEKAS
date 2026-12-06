"""Turn the Agent SDK's messages into LEKAS run events. Pure: no I/O, one message in, events out."""

import json
from typing import Literal

from claude_agent_sdk import (
    AssistantMessage,
    Message,
    RateLimitEvent,
    ResultMessage,
    StreamEvent,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from pydantic import BaseModel, ConfigDict, ValidationError

from lekas.core.runs import (
    DETAIL_LIMIT,
    DeltaEvent,
    FinishedEvent,
    LimitEvent,
    RunEvent,
    ThinkingEvent,
    ToolDoneEvent,
    ToolEvent,
    cut_detail,
    summarize_input,
)
from lekas.core.status import StatusTracker

SUMMARY_LIMIT = 160


class _TextPart(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    text: str = ""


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


def _from_assistant(message: AssistantMessage, status: StatusTracker) -> list[RunEvent]:
    events: list[RunEvent] = []
    for block in message.content:
        if isinstance(block, ThinkingBlock) and block.thinking.strip():
            events.append(ThinkingEvent(kind="thinking", text=block.thinking.strip()))
        if isinstance(block, ToolUseBlock):
            events.extend(_tool_use(block, status))
    return events


def _tool_use(block: ToolUseBlock, status: StatusTracker) -> list[RunEvent]:
    written = json.dumps(block.input, ensure_ascii=False)
    line = status.on_tool_use(block.id, block.name, block.input)
    shown = status.current
    tool = ToolEvent(
        kind="tool",
        tool_id=block.id,
        tool=block.name,
        summary=summarize_input(written, SUMMARY_LIMIT),
        label=shown.text,
        target=shown.target,
        input=cut_detail(written, DETAIL_LIMIT),
    )
    return [*([line] if line is not None else []), tool]


def _result_text(block: ToolResultBlock) -> str:
    if isinstance(block.content, str):
        return block.content
    parts = [_TextPart.model_validate(part) for part in block.content or []]
    return "\n".join(part.text for part in parts if part.type == "text")


def _from_user(message: UserMessage, status: StatusTracker) -> list[RunEvent]:
    if isinstance(message.content, str):
        return []
    results = [block for block in message.content if isinstance(block, ToolResultBlock)]
    done: list[RunEvent] = [
        ToolDoneEvent(
            kind="tool_done",
            tool_id=b.tool_use_id,
            ok=not b.is_error,
            output=cut_detail(_result_text(b), DETAIL_LIMIT),
        )
        for b in results
    ]
    lines = [status.on_tool_result(block.tool_use_id, _result_text(block)) for block in results]
    return [*done, *(line for line in lines if line is not None)]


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


def run_events_of(message: Message, status: StatusTracker) -> list[RunEvent]:
    """The run events one SDK message stands for (often none); ``status`` is the run's own status line."""
    if isinstance(message, StreamEvent):
        return _from_stream(message)
    if isinstance(message, AssistantMessage):
        return _from_assistant(message, status)
    if isinstance(message, UserMessage):
        return _from_user(message, status)
    if isinstance(message, ResultMessage):
        return _from_result(message)
    if isinstance(message, RateLimitEvent) and message.rate_limit_info.status == "rejected":
        return [LimitEvent(kind="limit", resets_at=message.rate_limit_info.resets_at)]
    return []
