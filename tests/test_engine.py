"""The engine turns real Agent SDK messages into run events, and a live run on the owner's plan streams them."""

import os
from pathlib import Path

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    RateLimitEvent,
    RateLimitInfo,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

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
from lekas.engine.claude import engine_options, run_prompt
from lekas.engine.inbox import Inbox
from lekas.engine.translate import run_events_of


def test_a_text_delta_becomes_an_answer_piece() -> None:
    frame = StreamEvent(
        uuid="u1",
        session_id="s1",
        event={"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Merhaba"}},
    )
    assert run_events_of(frame) == [DeltaEvent(kind="delta", text="Merhaba")]


def test_frames_without_answer_text_and_subagent_text_are_dropped() -> None:
    ping = StreamEvent(uuid="u2", session_id="s1", event={"type": "ping"})
    inner = StreamEvent(
        uuid="u3",
        session_id="s1",
        event={"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "x"}},
        parent_tool_use_id="t9",
    )
    assert run_events_of(ping) == []
    assert run_events_of(inner) == []


def test_a_tool_call_sets_the_status_and_is_recorded_short() -> None:
    message = AssistantMessage(
        content=[TextBlock(text="Bakıyorum."), ToolUseBlock(id="t1", name="WebSearch", input={"query": "a   b"})],
        model="claude-sonnet-5-5",
    )
    assert run_events_of(message) == [
        StatusEvent(kind="status", text="Web'de arıyor"),
        ToolEvent(kind="tool", tool_id="t1", tool="WebSearch", summary='{"query": "a b"}'),
    ]


def test_tool_results_report_success_and_failure() -> None:
    message = UserMessage(
        content=[
            ToolResultBlock(tool_use_id="t1", content="ok", is_error=False),
            ToolResultBlock(tool_use_id="t2", content="boom", is_error=True),
        ]
    )
    assert run_events_of(message) == [
        ToolDoneEvent(kind="tool_done", tool_id="t1", ok=True),
        ToolDoneEvent(kind="tool_done", tool_id="t2", ok=False),
    ]


def test_a_rejected_plan_limit_tells_when_work_can_resume() -> None:
    warning = RateLimitEvent(rate_limit_info=RateLimitInfo(status="allowed_warning"), uuid="u", session_id="s")
    hit = RateLimitEvent(
        rate_limit_info=RateLimitInfo(status="rejected", resets_at=1765000000), uuid="u", session_id="s"
    )
    assert run_events_of(warning) == []
    assert run_events_of(hit) == [LimitEvent(kind="limit", resets_at=1765000000)]


def test_the_result_closes_the_run() -> None:
    result = ResultMessage(
        subtype="success",
        duration_ms=1200,
        duration_api_ms=900,
        is_error=False,
        num_turns=2,
        session_id="s1",
        total_cost_usd=0.01,
        result="Bitti.",
    )
    assert run_events_of(result) == [
        FinishedEvent(
            kind="finished", ok=True, answer="Bitti.", turns=2, duration_ms=1200, cost_usd=0.01, session_id="s1"
        )
    ]


def test_status_lines_cover_built_ins_lekas_tools_and_unknown_tools() -> None:
    assert status_for_tool("Bash") == "Komut çalıştırıyor"
    assert status_for_tool("mcp__lekas__browser_act") == "Tarayıcıda çalışıyor"
    assert status_for_tool("mcp__github__list") == "Araç kullanıyor"
    assert status_for_tool("Something") == "Çalışıyor"
    assert summarize_input("x" * 10, 5) == "xxxx…"


@pytest.mark.live
@pytest.mark.anyio
async def test_a_live_run_on_the_owners_plan_streams_and_finishes(tmp_path: Path) -> None:
    if os.environ.get("LEKAS_LIVE") != "1":
        pytest.skip("live runs use the owner's Claude plan: set LEKAS_LIVE=1 to run")
    options = engine_options(tmp_path, "sonnet", {}, [])
    events: list[RunEvent] = [e async for e in run_prompt("Reply with exactly: LEKAS hazır", options, Inbox())]
    assert events[0] == StatusEvent(kind="status", text="Düşünüyor")
    assert any(isinstance(e, DeltaEvent) for e in events)
    finished = events[-1]
    assert isinstance(finished, FinishedEvent)
    assert finished.ok
    assert "LEKAS hazır" in finished.answer


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
