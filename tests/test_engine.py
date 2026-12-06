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
    ThinkingBlock,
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
    ThinkingEvent,
    ToolDoneEvent,
    ToolEvent,
)
from lekas.core.status import StatusTracker
from lekas.engine.claude import engine_options, run_prompt
from lekas.engine.inbox import Inbox
from lekas.engine.translate import run_events_of

PAGE = "[t1] Jobs | https://www.duunitori.fi/tyopaikat?q=x\n- link [e1]"


def test_a_text_delta_becomes_an_answer_piece() -> None:
    frame = StreamEvent(
        uuid="u1",
        session_id="s1",
        event={"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Merhaba"}},
    )
    assert run_events_of(frame, StatusTracker()) == [DeltaEvent(kind="delta", text="Merhaba")]


def test_frames_without_answer_text_and_subagent_text_are_dropped() -> None:
    ping = StreamEvent(uuid="u2", session_id="s1", event={"type": "ping"})
    inner = StreamEvent(
        uuid="u3",
        session_id="s1",
        event={"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "x"}},
        parent_tool_use_id="t9",
    )
    assert run_events_of(ping, StatusTracker()) == []
    assert run_events_of(inner, StatusTracker()) == []


def test_a_tool_call_sets_the_status_and_is_recorded_short() -> None:
    message = AssistantMessage(
        content=[TextBlock(text="Bakıyorum."), ToolUseBlock(id="t1", name="WebSearch", input={"query": "a   b"})],
        model="claude-sonnet-5-5",
    )
    assert run_events_of(message, StatusTracker()) == [
        StatusEvent(kind="status", text="Web'de aranıyor"),
        ToolEvent(
            kind="tool",
            tool_id="t1",
            tool="WebSearch",
            summary='{"query": "a b"}',
            label="Web'de aranıyor",
            input='{"query": "a   b"}',
        ),
    ]


def test_thinking_is_its_own_event_and_an_empty_one_is_dropped() -> None:
    thoughts = [
        ThinkingBlock(thinking=" Önce sayfayı açmalıyım. ", signature="s"),
        ThinkingBlock(thinking="", signature="s"),
    ]
    message = AssistantMessage(content=[*thoughts], model="claude-sonnet-5-5")
    assert run_events_of(message, StatusTracker()) == [ThinkingEvent(kind="thinking", text="Önce sayfayı açmalıyım.")]


def test_tool_results_report_success_and_failure() -> None:
    message = UserMessage(
        content=[
            ToolResultBlock(tool_use_id="t1", content="ok", is_error=False),
            ToolResultBlock(tool_use_id="t2", content="boom", is_error=True),
        ]
    )
    assert run_events_of(message, StatusTracker()) == [
        ToolDoneEvent(kind="tool_done", tool_id="t1", ok=True, output="ok"),
        ToolDoneEvent(kind="tool_done", tool_id="t2", ok=False, output="boom"),
    ]


def test_a_rejected_plan_limit_tells_when_work_can_resume() -> None:
    warning = RateLimitEvent(rate_limit_info=RateLimitInfo(status="allowed_warning"), uuid="u", session_id="s")
    hit = RateLimitEvent(
        rate_limit_info=RateLimitInfo(status="rejected", resets_at=1765000000), uuid="u", session_id="s"
    )
    assert run_events_of(warning, StatusTracker()) == []
    assert run_events_of(hit, StatusTracker()) == [LimitEvent(kind="limit", resets_at=1765000000)]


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
    assert run_events_of(result, StatusTracker()) == [
        FinishedEvent(
            kind="finished", ok=True, answer="Bitti.", turns=2, duration_ms=1200, cost_usd=0.01, session_id="s1"
        )
    ]


def test_a_repeated_status_is_not_sent_again_and_the_page_is_learnt_from_the_answer() -> None:
    status = StatusTracker()
    opened = AssistantMessage(
        content=[
            ToolUseBlock(
                id="t1", name="mcp__lekas__browser_open", input={"url": "https://www.duunitori.fi/tyopaikat?q=x"}
            )
        ],
        model="claude-sonnet-5-5",
    )
    assert run_events_of(opened, status) == [
        StatusEvent(kind="status", text="Sayfa açılıyor", target="duunitori.fi"),
        ToolEvent(
            kind="tool",
            tool_id="t1",
            tool="mcp__lekas__browser_open",
            summary='{"url": "https://www.duunitori.fi/tyopaikat?q=x"}',
            label="Sayfa açılıyor",
            target="duunitori.fi",
            input='{"url": "https://www.duunitori.fi/tyopaikat?q=x"}',
        ),
    ]
    answer = UserMessage(
        content=[
            ToolResultBlock(
                tool_use_id="t1",
                content=[{"type": "text", "text": PAGE}],
            )
        ]
    )
    assert run_events_of(answer, status) == [
        ToolDoneEvent(kind="tool_done", tool_id="t1", ok=True, output=PAGE),
        StatusEvent(
            kind="status", text="Düşünüyor", target=None
        ),  # no tool is in flight: the model is what is waited on
    ]
    click = ToolUseBlock(id="t2", name="mcp__lekas__browser_act", input={"steps": [{"do": "click", "ref": "e1"}]})
    first = run_events_of(AssistantMessage(content=[click], model="m"), status)
    assert first[0] == StatusEvent(kind="status", text="Sayfada tıklanıyor", target="duunitori.fi")
    again = ToolUseBlock(id="t3", name="mcp__lekas__browser_act", input={"steps": [{"do": "click", "ref": "e2"}]})
    second = run_events_of(AssistantMessage(content=[again], model="m"), status)
    assert [event.kind for event in second] == ["tool"]
    assert isinstance(second[0], ToolEvent)
    assert (second[0].label, second[0].target) == ("Sayfada tıklanıyor", "duunitori.fi")  # the chip still says it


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
