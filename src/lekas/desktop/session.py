"""One run's computer-use state: the last snapshot of each app, so that act steps can name elements by ref."""

from dataclasses import dataclass, field

from lekas.core.ax_outline import Outline, outline_of
from lekas.core.desktop import DesktopError, Window
from lekas.desktop import ax, capture
from lekas.desktop.macos import CFObject

ELEMENTS_PER_LINE = 4


@dataclass(frozen=True)
class Snapshot:
    """An app's front window as read: the window, its outline and the live element behind each ref's path."""

    window: Window
    outline: Outline
    elements: dict[tuple[int, ...], CFObject]
    budget_hit: bool
    max_lines: int


@dataclass
class DesktopSession:
    """The last snapshot taken in this run (refs point into it)."""

    last: Snapshot | None = field(default=None)


def take_snapshot(app: str | None, max_lines: int) -> Snapshot:
    """Read the front window of ``app`` (or of the frontmost window's app) as an outline with refs."""
    return snapshot_of(capture.front_window(app), max_lines)


def snapshot_of(window: Window, max_lines: int) -> Snapshot:
    """Read ``window``'s app's front window as an outline with refs."""
    tree, walk = ax.read_window(window.pid, max_lines * ELEMENTS_PER_LINE)
    return Snapshot(window, outline_of(tree, max_lines), walk.elements, walk.budget <= 0, max_lines)


def snapshot_text(snapshot: Snapshot) -> str:
    """The snapshot as the model reads it: a header line, then the outline."""
    window, outline = snapshot.window, snapshot.outline
    header = f'{window.app} window "{window.title}": {len(outline.refs)} refs'
    cut = " (element budget hit)" if snapshot.budget_hit else ""
    more = f"\n… {outline.left_out} more lines (raise max_lines)" if outline.left_out else ""
    return f"{header}{cut}\n{outline.text}{more}"


def element_of(session: DesktopSession, ref: str) -> CFObject:
    """The live element ``ref`` names in the session's last snapshot."""
    last = session.last
    path = last.outline.refs.get(ref) if last else None
    if last is None or path is None:
        known = f"refs e1..e{len(last.outline.refs)}" if last else "no snapshot yet"
        raise DesktopError(f"unknown ref {ref!r} ({known}); take desktop_snapshot first")
    return last.elements[path]
