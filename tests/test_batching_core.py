"""The text batcher: the first text at once, later text merged per window or size, order kept around other events."""

from lekas.core.batching import TextBatcher
from lekas.core.runs import DeltaEvent, RunEvent, StatusEvent, ToolEvent


def delta(text: str) -> DeltaEvent:
    return DeltaEvent(kind="delta", text=text)


def test_the_first_text_goes_out_at_once_and_later_text_waits_for_the_window() -> None:
    batcher = TextBatcher(window_seconds=0.05, max_bytes=2048)
    assert batcher.push(delta("Mer"), 0.0) == [delta("Mer")]
    assert batcher.push(delta("ha"), 0.01) == []
    assert batcher.push(delta("ba"), 0.02) == []
    assert batcher.due_at() == 0.05
    assert batcher.push(delta("!"), 0.06) == [delta("haba!")]
    assert batcher.due_at() is None


def test_a_timer_flush_sends_what_waits_and_opens_the_next_window() -> None:
    batcher = TextBatcher(window_seconds=0.05, max_bytes=2048)
    batcher.push(delta("a"), 0.0)
    batcher.push(delta("b"), 0.01)
    assert batcher.flush(0.05) == [delta("b")]
    assert batcher.flush(0.06) == []
    assert batcher.push(delta("c"), 0.07) == []
    assert batcher.due_at() == 0.10


def test_two_kilobytes_collected_go_out_before_the_window_ends() -> None:
    batcher = TextBatcher(window_seconds=0.05, max_bytes=2048)
    batcher.push(delta("x"), 0.0)
    assert batcher.push(delta("ş" * 1000), 0.001) == []  # 2,000 bytes: ş is two bytes in UTF-8
    assert batcher.push(delta("ş" * 24), 0.002) == [delta("ş" * 1024)]


def test_any_other_event_flushes_the_waiting_text_first_and_the_next_text_goes_out_at_once() -> None:
    batcher = TextBatcher(window_seconds=0.05, max_bytes=2048)
    status = StatusEvent(kind="status", text="Web'de arıyor")
    tool = ToolEvent(kind="tool", tool_id="t1", tool="WebSearch", summary="q")
    out: list[RunEvent] = []
    for event, now in [
        (delta("a"), 0.0),
        (delta("b"), 0.01),
        (delta("c"), 0.02),
        (status, 0.03),
        (tool, 0.03),
        (delta("d"), 0.04),
    ]:
        out += batcher.push(event, now)
    assert out == [delta("a"), delta("bc"), status, tool, delta("d")]
