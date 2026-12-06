"""Read an app's front window through the Accessibility API, as a tree of AXNode plus the live element of each node.

Reading uses one AXUIElementCopyMultipleAttributeValues call per element (Calculator's window: 34 elements in 7.5 ms).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import cast

from lekas.core.ax_outline import ACTIONABLE_ROLES, AXNode
from lekas.core.desktop import DesktopError
from lekas.desktop.macos import CFObject, application_services

ATTRIBUTES = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXChildren")
MAX_DEPTH = 40
AX_SUCCESS = 0


@dataclass
class Walk:
    """The live elements met while reading a tree, by their path of child indexes, and the element budget left."""

    budget: int
    elements: dict[tuple[int, ...], CFObject] = field(default_factory=dict[tuple[int, ...], CFObject])


def _text(raw: object) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, bool | int | float):
        return str(int(raw)) if isinstance(raw, bool) else str(raw)
    return ""


def _children(raw: object) -> Sequence[CFObject]:
    if isinstance(raw, Sequence) and not isinstance(raw, str):
        return list(cast(Sequence[CFObject], raw))  # PyObjC's NSArray of AXUIElements
    return []


def read_node(element: CFObject, path: tuple[int, ...], walk: Walk) -> AXNode:
    """``element`` and its descendants as AXNode, until the walk's budget or MAX_DEPTH runs out."""
    walk.budget -= 1
    walk.elements[path] = element
    error, values = application_services().AXUIElementCopyMultipleAttributeValues(element, ATTRIBUTES, 0, None)
    if error != AX_SUCCESS or values is None or len(values) != len(ATTRIBUTES):
        return AXNode(role="", label="", value="", children=())
    role, subrole, title, description, value, children = values
    kids: list[AXNode] = []
    for index, child in enumerate(_children(children)):
        if walk.budget <= 0 or len(path) >= MAX_DEPTH:
            break
        kids.append(read_node(child, (*path, index), walk))
    named_by_subrole = _text(subrole).removeprefix("AX") if _text(role) in ACTIONABLE_ROLES else ""
    label = _text(title) or _text(description) or named_by_subrole
    return AXNode(role=_text(role), label=label, value=_text(value), children=tuple(kids))


def window_element(pid: int) -> CFObject:
    """The focused (else main, else first) window of the app with ``pid``."""
    services = application_services()
    if not services.AXIsProcessTrusted():
        raise DesktopError("macOS has not granted Accessibility to the process that runs LEKAS")
    app = services.AXUIElementCreateApplication(pid)
    for attribute in ("AXFocusedWindow", "AXMainWindow"):
        error, window = services.AXUIElementCopyAttributeValue(app, attribute, None)
        if error == AX_SUCCESS and window is not None and not isinstance(window, Sequence):
            return window
    error, windows = services.AXUIElementCopyAttributeValue(app, "AXWindows", None)
    found = _children(windows)
    if error != AX_SUCCESS or not found:
        raise DesktopError(f"the app with pid {pid} shows no window to Accessibility (AX error {error})")
    return found[0]


def read_window(pid: int, max_elements: int) -> tuple[AXNode, Walk]:
    """The front window of the app with ``pid`` as a tree of at most ``max_elements`` elements."""
    walk = Walk(budget=max_elements)
    return read_node(window_element(pid), (), walk), walk
