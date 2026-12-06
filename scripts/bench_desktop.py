"""Computer-use benchmark on this Mac: screenshot, snapshot and act latency against a Calculator it opens and closes.

Refuses to run when Calculator is already open (it only drives its own). Usage: uv run python scripts/bench_desktop.py
"""

import os
import signal
import statistics
import subprocess
import sys
import time
from collections.abc import Callable

from lekas.core.ax_outline import ref_of
from lekas.core.desktop import Window
from lekas.core.desktop_act import Press
from lekas.desktop import capture
from lekas.desktop.act import do_step, run_steps
from lekas.desktop.apps import open_in_background
from lekas.desktop.session import DesktopSession, take_snapshot

ROUNDS = 10


def median_ms[T](action: Callable[[], T]) -> tuple[float, T]:
    """The median wall time of ROUNDS calls of ``action`` in ms, and its last result."""
    times: list[float] = []
    result = action()
    for _ in range(ROUNDS):
        began = time.perf_counter()
        result = action()
        times.append((time.perf_counter() - began) * 1000)
    return statistics.median(times), result


def bench(window: Window) -> list[str]:
    """One line per measure."""
    shot_ms, (jpeg, picture) = median_ms(lambda: capture.window_shot(window, 1280))
    snap_ms, snapshot = median_ms(lambda: take_snapshot("com.apple.calculator", 300))
    session = DesktopSession(last=snapshot)
    press = Press(do="press", ref=ref_of(snapshot.outline, "button", "7"))
    press_ms, _ = median_ms(lambda: do_step(session, window.pid, press))
    step_ms, report = median_ms(lambda: run_steps(session, [press]))
    return [
        f"screenshot (window): {shot_ms:.0f} ms, {picture.width}x{picture.height} px, {len(jpeg)} bytes",
        f"snapshot: {snap_ms:.1f} ms, {len(snapshot.outline.text)} chars, {len(snapshot.outline.refs)} refs",
        f"act press (AX only): {press_ms:.1f} ms",
        f"act step (press + settle + change report): {step_ms:.0f} ms -> {report.splitlines()[0]}",
    ]


def main() -> int:
    """Open Calculator in the background, measure, close it."""
    if subprocess.run(["/usr/bin/pgrep", "-x", "Calculator"], capture_output=True, check=False).returncode == 0:
        sys.stderr.write("Calculator is already open; close it first (the benchmark only drives its own)\n")
        return 1
    began = time.perf_counter()
    window = open_in_background("com.apple.calculator")
    lines = [f"open Calculator to its window: {(time.perf_counter() - began) * 1000:.0f} ms"]
    try:
        lines += bench(window)
    finally:
        os.kill(window.pid, signal.SIGTERM)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
