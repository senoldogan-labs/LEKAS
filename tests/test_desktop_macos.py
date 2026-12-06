"""Computer use on the real Mac, against a Calculator this test opens and closes (never the owner's apps)."""

import base64
import os
import signal
import subprocess
import time
from collections.abc import Iterator

import pytest

from lekas.core.desktop import Window
from lekas.desktop import capture, tools
from lekas.desktop.session import DesktopSession

pytestmark = pytest.mark.macos


@pytest.fixture
def calculator() -> Iterator[Window]:
    """A Calculator window opened in the background for the test; refuses to touch one the owner already has open."""
    if calculator_running():
        pytest.fail("Calculator is already open: close it first, the test only drives a Calculator it opens itself")
    subprocess.run(["/usr/bin/open", "-g", "-a", "Calculator"], check=True)
    window = calculator_window()
    yield window
    os.kill(window.pid, signal.SIGTERM)
    while calculator_running():
        time.sleep(0.05)


def calculator_window() -> Window:
    for _ in range(200):
        if found := [w for w in capture.windows() if w.app in ("Calculator", "Hesap Makinesi")]:
            return found[0]
        time.sleep(0.05)
    pytest.fail("Calculator showed no window within 10 s")


def calculator_running() -> bool:
    return subprocess.run(["/usr/bin/pgrep", "-x", "Calculator"], capture_output=True, check=False).returncode == 0


def test_screenshot_returns_a_small_jpeg_of_the_window(calculator: Window) -> None:
    result = tools.screenshot(tools.ScreenshotInput(app="Calculator", max_edge=400))
    image = result.content[0]
    assert isinstance(image, tools.ImageContent)
    data = base64.b64decode(image.data)
    assert data.startswith(b"\xff\xd8")
    assert len(data) < 60_000


def test_snapshot_reads_calculator_buttons_with_refs(calculator: Window) -> None:
    session = DesktopSession()
    result = tools.snapshot(session, tools.SnapshotInput(app="com.apple.calculator", max_lines=300))
    text = result.content[0]
    assert isinstance(text, tools.TextContent)
    assert calculator.app in text.text
    assert '] button "7"' in text.text
    assert session.last is not None
    assert session.last.window.pid == calculator.pid
