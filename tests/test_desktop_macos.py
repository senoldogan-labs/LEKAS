"""Computer use on the real Mac, against a Calculator this test opens and closes (never the owner's apps)."""

import base64
import os
import signal
import subprocess
import time
from collections.abc import Iterator

import pytest

from lekas.core.ax_outline import ref_of
from lekas.core.desktop import Window
from lekas.desktop import tools
from lekas.desktop.act import run_steps
from lekas.desktop.apps import apple_script, open_in_background
from lekas.desktop.session import DesktopSession

pytestmark = pytest.mark.macos
CLEAR = "Tümünü Sil"  # Calculator's AC button on this Turkish Mac


@pytest.fixture
def calculator() -> Iterator[Window]:
    """A Calculator window opened in the background for the test; refuses to touch one the owner already has open."""
    if calculator_running():
        pytest.fail("Calculator is already open: close it first, the test only drives a Calculator it opens itself")
    window = open_in_background("com.apple.calculator")
    yield window
    os.kill(window.pid, signal.SIGTERM)
    while calculator_running():
        time.sleep(0.05)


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


def test_act_presses_types_and_reports_changes_without_moving_the_pointer(calculator: Window) -> None:
    session = DesktopSession()
    snapshot = tools.snapshot(session, tools.SnapshotInput(app="Calculator", max_lines=300)).content[0]
    assert isinstance(snapshot, tools.TextContent)
    assert session.last is not None
    outline = session.last.outline
    steps = tools.ActInput.model_validate(
        {
            "steps": [
                {"do": "press", "ref": ref_of(outline, "button", CLEAR)},
                {"do": "press", "ref": ref_of(outline, "button", "7")},
                {"do": "type", "text": "+2"},
                {"do": "keys", "chord": "return"},
            ]
        }
    ).steps
    report = run_steps(session, steps)
    assert "FAILED" not in report
    assert "pointer" not in report  # every step went through Accessibility or key events to the app's pid
    assert '+ statictext = "\u200e7\u200e+\u200e2"' in report.split("3. type")[1]
    assert '+ statictext = "\u200e9"' in report.split("4. keys")[1]


def test_apps_lists_calculator_and_apple_script_runs(calculator: Window) -> None:
    listed = tools.apps(tools.AppsInput(do="list")).content[0]
    assert isinstance(listed, tools.TextContent)
    assert f"{calculator.app} (pid {calculator.pid})" in listed.text
    assert apple_script("return 1 + 1", 10) == "2"
