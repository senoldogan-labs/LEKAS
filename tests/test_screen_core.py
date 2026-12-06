"""The pure parts of a run's live screen: Chrome's frame event, the frame the apps get, and the pace per reader."""

import pytest

from lekas.core.screen import MIN_FRAME_GAP_SECONDS, CdpFrame, ScreenFrame, frame_of, seconds_until_next_frame

# What Chrome sends for `Page.screencastFrame`: more metadata than the screen uses.
CHROME_EVENT = """{
  "data": "/9j/4AAQ",
  "sessionId": 7,
  "metadata": {"offsetTop": 0, "pageScaleFactor": 1, "deviceWidth": 390.4, "deviceHeight": 844.0,
               "scrollOffsetX": 0, "scrollOffsetY": 120.5, "timestamp": 1790000000.5}
}"""


def test_a_chrome_frame_becomes_the_frame_the_apps_get_with_the_viewport_in_css_pixels() -> None:
    frame = frame_of(CdpFrame.model_validate_json(CHROME_EVENT), "https://example.com/a", "Örnek")
    assert frame == ScreenFrame(url="https://example.com/a", title="Örnek", width=390, height=844, jpeg="/9j/4AAQ")
    assert set(ScreenFrame.model_fields) == {"url", "title", "width", "height", "jpeg"}  # the contract's data keys


def test_the_acknowledgement_carries_the_session_id_chrome_sent() -> None:
    assert CdpFrame.model_validate_json(CHROME_EVENT).session_id == 7


@pytest.mark.parametrize(
    ("last_sent", "now", "wait"),
    [(None, 5.0, 0.0), (5.0, 5.03, MIN_FRAME_GAP_SECONDS - 0.03), (5.0, 5.1, 0.0), (5.0, 9.0, 0.0)],
)
def test_a_reader_is_sent_at_most_ten_frames_a_second(last_sent: float | None, now: float, wait: float) -> None:
    assert seconds_until_next_frame(last_sent, now) == pytest.approx(wait)
