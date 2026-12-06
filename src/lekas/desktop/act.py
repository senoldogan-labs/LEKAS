"""Run a batch of act steps on the app of the last snapshot and say what each step changed.

Steps go through Accessibility (AXPress, AXValue) or as key events posted to the app's pid: neither moves the owner's
pointer nor brings the app forward (measured on Calculator: AXPress 3 ms, typed keys reach a background app). Only a
click on a point, or a press on an element without a press action, uses the real pointer; it is refused when another
app's window covers the point, and the pointer is put back afterwards.
"""

import time
from collections.abc import Sequence
from typing import cast

from lekas.core.desktop import DesktopError, Rect
from lekas.core.desktop_act import AnyStep, Click, Keys, Press, SetValue, TypeText, outline_change, parse_chord
from lekas.desktop import capture
from lekas.desktop.macos import CFObject, CGPoint, CGSize, application_services, quartz
from lekas.desktop.session import DesktopSession, Snapshot, element_of, snapshot_of

AX_SUCCESS = 0
AX_ACTION_UNSUPPORTED = -25206
POINT_TYPE, SIZE_TYPE = 1, 2  # kAXValueCGPointType, kAXValueCGSizeType
HID_TAP = 0  # kCGHIDEventTap
LEFT_DOWN, LEFT_UP = 1, 2  # kCGEventLeftMouseDown, kCGEventLeftMouseUp
SETTLE_POLL_S = 0.015  # a snapshot of a small window takes ~7 ms
SETTLE_MAX_S = 0.3


def _ax(code: int, what: str) -> None:
    if code != AX_SUCCESS:
        raise DesktopError(f"{what} failed with AX error {code}")


def _ax_value(element: CFObject, attribute: str, kind: int) -> object:
    services = application_services()
    code, value = services.AXUIElementCopyAttributeValue(element, attribute, None)
    if code != AX_SUCCESS or value is None or isinstance(value, Sequence):
        raise DesktopError(f"the element has no {attribute} to click at (AX error {code})")
    decoded, out = services.AXValueGetValue(value, kind, None)
    if not decoded:
        raise DesktopError(f"the element's {attribute} could not be decoded")
    return out


def _centre(element: CFObject) -> CGPoint:
    origin = cast(CGPoint, _ax_value(element, "AXPosition", POINT_TYPE))  # AXValueGetValue of a CGPoint value
    size = cast(CGSize, _ax_value(element, "AXSize", SIZE_TYPE))  # AXValueGetValue of a CGSize value
    return quartz().CGPointMake(origin.x + size.width / 2, origin.y + size.height / 2)


def pointer_click(pid: int, at: CGPoint) -> None:
    """Click ``at`` with the real pointer when ``pid``'s window is on top there, then put the pointer back."""
    on_top = next((w for w in capture.windows() if _contains(w.frame, at)), None)
    if on_top is None or on_top.pid != pid:
        owner = on_top.app if on_top else "no window"
        raise DesktopError(f"point ({at.x:g},{at.y:g}) is covered by {owner}; bring the app forward first")
    q = quartz()
    home = q.CGEventGetLocation(q.CGEventCreate(None))
    for kind in (LEFT_DOWN, LEFT_UP):
        q.CGEventPost(HID_TAP, q.CGEventCreateMouseEvent(None, kind, at, 0))
    q.CGWarpMouseCursorPosition(home)


def _contains(frame: Rect, at: CGPoint) -> bool:
    return frame.x <= at.x < frame.x + frame.width and frame.y <= at.y < frame.y + frame.height


def type_text(pid: int, text: str) -> None:
    """Send ``text`` to ``pid`` as one Unicode key event per character (layout-independent; apps such as Calculator
    read only the first character of an event that carries several)."""
    q = quartz()
    for character in text:
        for down in (True, False):
            event = q.CGEventCreateKeyboardEvent(None, 0, down)
            q.CGEventKeyboardSetUnicodeString(event, len(character.encode("utf-16-le")) // 2, character)
            q.CGEventPostToPid(pid, event)


def press_keys(pid: int, chord: str) -> None:
    """Send the key chord (``cmd+s``) to ``pid``."""
    try:
        parsed = parse_chord(chord)
    except ValueError as error:
        raise DesktopError(str(error)) from error
    q = quartz()
    for down in (True, False):
        event = q.CGEventCreateKeyboardEvent(None, parsed.key_code, down)
        q.CGEventSetFlags(event, parsed.flags)
        if parsed.character is not None:  # the owner's Mac uses a Finnish layout: ANSI codes alone miss punctuation
            q.CGEventKeyboardSetUnicodeString(event, 1, parsed.character)
        q.CGEventPostToPid(pid, event)


def do_step(session: DesktopSession, pid: int, step: AnyStep) -> str:
    """Do one step; returns how it was delivered."""
    services = application_services()
    match step:
        case Press(ref=ref):
            element = element_of(session, ref)
            code = services.AXUIElementPerformAction(element, "AXPress")
            if code == AX_ACTION_UNSUPPORTED:
                pointer_click(pid, _centre(element))
                return "pointer click"
            _ax(code, f"AXPress on {ref}")
        case SetValue(ref=ref, text=text):
            _ax(services.AXUIElementSetAttributeValue(element_of(session, ref), "AXValue", text), f"set value of {ref}")
        case TypeText(text=text, ref=ref):
            if ref is not None:
                _ax(services.AXUIElementSetAttributeValue(element_of(session, ref), "AXFocused", True), f"focus {ref}")  # noqa: FBT003 - C API
            type_text(pid, text)
            return "keys"
        case Keys(chord=chord):
            press_keys(pid, chord)
            return "keys"
        case Click(x=x, y=y):
            pointer_click(pid, quartz().CGPointMake(x, y))
            return "pointer click"
    return "ax"


def settled(before: Snapshot) -> Snapshot:
    """The window read again until the step's effect shows and holds for two reads in a row, or SETTLE_MAX_S."""
    deadline = time.monotonic() + SETTLE_MAX_S
    after = before
    while time.monotonic() < deadline:
        time.sleep(SETTLE_POLL_S)
        latest = snapshot_of(before.window, before.max_lines)
        if latest.outline.text == after.outline.text != before.outline.text:
            return latest
        after = latest
    return after


def run_steps(session: DesktopSession, steps: list[AnyStep]) -> str:
    """Do ``steps`` in order on the last snapshot's app; one report line per step with what changed. Stops at the
    first step that fails. Refs of later steps are resolved in the newest snapshot, renewed after every step."""
    if session.last is None:
        raise DesktopError("no snapshot yet; take desktop_snapshot first so steps can name elements by ref")
    report: list[str] = []
    for number, step in enumerate(steps, start=1):
        before = session.last
        try:
            how = do_step(session, before.window.pid, step)
        except DesktopError as error:
            report.append(f"{number}. {step.do}: FAILED, {error}; later steps not done")
            break
        session.last = settled(before)
        change = outline_change(before.outline.text, session.last.outline.text).replace("\n", "\n   ")
        report.append(f"{number}. {step.do} ({how}):\n   {change}")
    return "\n".join(report)
