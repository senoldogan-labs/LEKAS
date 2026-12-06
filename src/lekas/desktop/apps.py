"""Apps on the Mac: which have windows, open one without taking the owner's focus, bring one forward, and AppleScript.

Running apps are read from the window server's live window list (NSWorkspace's lists only update on a Cocoa run loop,
which the daemon does not run); opening goes through `open`, which LaunchServices resolves by name or bundle id.
"""

import subprocess
import time

from lekas.core.desktop import DesktopError, Window, is_bundle_id
from lekas.desktop import capture

OPEN = "/usr/bin/open"
OSASCRIPT = "/usr/bin/osascript"
WINDOW_WAIT_S = 10.0
POLL_S = 0.05


def apps_text() -> str:
    """One line per app with a window on screen, front to back: its name, pid and window titles."""
    titles: dict[tuple[str, int], list[str]] = {}
    for window in capture.windows():
        titles.setdefault((window.app, window.pid), []).append(window.title)
    lines = [f"{app} (pid {pid}): " + ", ".join(f'"{t}"' for t in names if t) for (app, pid), names in titles.items()]
    return "\n".join(line.removesuffix(": ") for line in lines) or "no app has a window on screen"


def _run(command: list[str], timeout_s: float) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s, check=False)  # noqa: S603 - fixed binaries
    except subprocess.TimeoutExpired as error:
        raise DesktopError(f"{command[0]} did not finish in {timeout_s:g} s: args={command[1:]}") from error
    if done.returncode != 0:
        raise DesktopError(
            f"{command[0]} failed: args={command[1:]} code={done.returncode} stderr={done.stderr[-500:]!r}"
        )
    return done.stdout


def _window_of(name: str) -> Window:
    deadline = time.monotonic() + WINDOW_WAIT_S
    while True:
        try:
            return capture.front_window(name)
        except DesktopError:
            if time.monotonic() > deadline:
                raise
            time.sleep(POLL_S)


def open_in_background(name: str) -> Window:
    """Open the app ``name`` (or bundle id) without bringing it forward, and wait for its window."""
    _run([OPEN, "-g", "-b" if is_bundle_id(name) else "-a", name], WINDOW_WAIT_S)
    return _window_of(name)


def bring_forward(name: str) -> Window:
    """Bring the app ``name`` (or bundle id) to the front, opening it if needed, and wait for its window."""
    _run([OPEN, "-b" if is_bundle_id(name) else "-a", name], WINDOW_WAIT_S)
    return _window_of(name)


def apple_script(source: str, timeout_s: float) -> str:
    """Run AppleScript ``source`` with osascript and return what it printed."""
    return _run([OSASCRIPT, "-e", source], timeout_s).strip()
