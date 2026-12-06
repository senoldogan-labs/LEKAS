"""When a step stays silent the line says who is waited on and for how long: pure, driven by explicit times."""

from lekas.core.runs import StatusEvent, ToolDoneEvent, ToolEvent
from lekas.core.silence import SilenceTracker, step_time, wait_reason, waited_text


def status(text: str, target: str | None) -> StatusEvent:
    return StatusEvent(kind="status", text=text, target=target)


def test_updates_come_at_20_45_90_and_180_seconds_and_then_every_three_minutes() -> None:
    tracker = SilenceTracker(100.0)
    assert tracker.due(119.9) is None
    texts = [(tracker.due(100.0 + s) or status("", None)).text for s in (20.0, 45.0, 90.0, 180.0, 360.0, 540.0)]
    assert texts == [f"Model yanıtı bekleniyor · {t}" for t in ("20 sn", "45 sn", "90 sn", "3 dk", "6 dk", "9 dk")]


def test_a_step_is_not_reported_twice_and_a_late_check_reports_the_step_it_is_in() -> None:
    tracker = SilenceTracker(0.0)
    first = tracker.due(21.0)
    assert first is not None
    assert first.text.endswith("20 sn")
    assert tracker.due(22.0) is None
    late = tracker.due(100.0)
    assert late is not None
    assert late.text.endswith("90 sn")
    assert tracker.due(101.0) is None


def test_seconds_until_the_next_update() -> None:
    tracker = SilenceTracker(10.0)
    assert tracker.seconds_until_due(15.0) == 15.0
    tracker.due(30.0)
    assert (tracker.seconds_until_due(31.0), tracker.seconds_until_due(500.0)) == (24.0, 0.0)


def test_a_tool_in_flight_is_the_one_waited_on_and_its_site_is_named() -> None:
    tracker = SilenceTracker(0.0)
    tracker.seen(status("Sayfa açılıyor", "duunitori.fi"))
    tracker.seen(ToolEvent(kind="tool", tool_id="t1", tool="mcp__lekas__browser_open", summary=""))
    assert tracker.due(20.0) == status("Sayfanın yanıtı bekleniyor · 20 sn", "duunitori.fi")
    tracker.seen(ToolDoneEvent(kind="tool_done", tool_id="t1", ok=True))
    tracker.alive(25.0)
    assert tracker.due(45.0) == status("Model yanıtı bekleniyor · 20 sn", None)


def test_any_message_ends_the_silence_and_gives_back_the_line_it_covered() -> None:
    tracker = SilenceTracker(0.0)
    assert tracker.alive(5.0) is None
    tracker.seen(status("Komut çalıştırılıyor", None))
    assert tracker.due(26.0) is not None
    assert tracker.alive(30.0) == status("Komut çalıştırılıyor", None)
    assert tracker.alive(31.0) is None
    assert tracker.due(40.0) is None


def test_what_a_wait_is_called_by_who_it_waits_on() -> None:
    tools = ("mcp__lekas__browser_act", "mcp__lekas__desktop_act", "WebFetch", "Bash", "Task", None)
    assert [wait_reason(tool) for tool in tools] == [
        "Sayfanın yanıtı bekleniyor", "Uygulamanın yanıtı bekleniyor", "Web'in yanıtı bekleniyor",
        "Komutun bitmesi bekleniyor", "Aracın yanıtı bekleniyor", "Model yanıtı bekleniyor",
    ]  # fmt: skip


def test_the_wait_reads_in_seconds_then_minutes() -> None:
    assert [waited_text(s) for s in (20.0, 45.0, 90.0, 119.0, 120.0, 180.0, 540.0)] == [
        "20 sn", "45 sn", "90 sn", "119 sn", "2 dk", "3 dk", "9 dk",
    ]  # fmt: skip
    assert [step_time(n) for n in range(6)] == [20.0, 45.0, 90.0, 180.0, 360.0, 540.0]
