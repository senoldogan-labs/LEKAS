"""The compact page outline a model reads instead of the page: built from Playwright's AI aria snapshot.

A snapshot line looks like ``- button "Send" [ref=e13] [cursor=pointer] [box=117,128,47,21]``. The outline keeps what
a model can act on or read and drops the rest, because the outline is the main token cost of every browser step:

- layout wrappers without a name or text (``generic``, ``group``, ``list`` …) vanish and their children move up;
- link targets (``/url``) and separator text (``|``, ``·``) are dropped;
- only elements a model can act on keep their ref, written as ``[e13]``;
- a native dropdown's options fold onto its own line, the selected one marked with ``*``;
- headings become ``h1`` … ``h6`` and paragraphs and plain text become bare text.

When the outline is longer than its budget, the lines far outside the viewport are cut first (one screen above and
two below stay), then the end; the outline then says how many lines it cut and how to see them.
"""

import json
import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

_LINE = re.compile(r"^(?P<indent> *)- (?P<body>.*)$")
_SHAPE = re.compile(
    r'^(?P<role>/?[\w-]+)(?: "(?P<name>(?:[^"\\]|\\.)*)")?(?P<attrs>(?: \[[^\]]*\])*)(?::(?: (?P<inline>.*))?)?$'
)
_ATTR = re.compile(r"\[([^\]]*)\]")
_TRANSPARENT = frozenset({"generic", "group", "list", "rowgroup", "cell", "none", "presentation", "table", "row"})
_ACTIONABLE = frozenset(
    {
        "button", "link", "textbox", "searchbox", "checkbox", "radio", "combobox", "listbox", "option", "menuitem",
        "menuitemcheckbox", "menuitemradio", "tab", "switch", "slider", "spinbutton", "treeitem",
    }
)  # fmt: skip
_BARE_TEXT = frozenset({"text", "paragraph", "strong", "emphasis", "code", "time"})
_KEPT_ATTRS = frozenset({"checked", "disabled", "expanded", "pressed", "selected", "checked=mixed", "required"})
_SEPARATORS = frozenset("|·•\u2013\u2014-,.:;/\\*~»«\u203a\u2039…")
_MAX_LINE_CHARS = 300


@dataclass(frozen=True, slots=True)
class Node:
    """One element or text line of an aria snapshot, its box made absolute to the top page's viewport."""

    depth: int
    role: str
    name: str
    ref: str | None
    attrs: tuple[str, ...]
    inline: str | None
    top: float | None  # the element's top edge in viewport pixels; None when the snapshot gave no box


class Outline(BaseModel):
    """A rendered outline and what was left out of it."""

    model_config = ConfigDict(frozen=True)

    text: str
    cut_lines: int  # lines of the full outline that did not fit the budget


def _unquote(value: str) -> str:
    """A YAML scalar as written by Playwright: double-quoted values are JSON strings."""
    if len(value) >= 2 and value[0] == value[-1] == '"':  # noqa: PLR2004 -- the two quotes
        decoded: str = json.loads(value)  # pyright: ignore[reportAny] -- a JSON string literal decodes to str
        return decoded
    return value


def _node(depth: int, body: str, origin: float) -> Node | None:
    """One snapshot line as a node, or None when the line has no known shape."""
    shape = _SHAPE.match(body)
    if shape is None:
        return None
    attrs: tuple[str, ...] = tuple(str(a) for a in _ATTR.findall(shape.group("attrs")))  # pyright: ignore[reportAny] -- one group: str
    ref = next((a.removeprefix("ref=") for a in attrs if a.startswith("ref=")), None)
    box = next((a.removeprefix("box=") for a in attrs if a.startswith("box=")), None)
    top = origin + float(box.split(",")[1]) if box is not None else None
    inline = shape.group("inline")
    return Node(
        depth=depth,
        role=shape.group("role"),
        name=(shape.group("name") or "").replace('\\"', '"'),
        ref=ref,
        attrs=tuple(a for a in attrs if a in _KEPT_ATTRS or a.startswith("level=") or a == "cursor=pointer"),
        inline=_unquote(inline) if inline is not None else None,
        top=top,
    )


def parse_snapshot(snapshot: str) -> list[Node]:
    """Every node of an AI aria snapshot; boxes inside an iframe are moved by the iframe's own top edge."""
    nodes: list[Node] = []
    frames: list[tuple[int, float]] = []  # (depth, top) of the iframes that enclose the current line
    for raw in snapshot.split("\n"):
        line = _LINE.match(raw)
        if line is None:
            continue
        depth = len(line.group("indent")) // 2
        while frames and frames[-1][0] >= depth:
            frames.pop()
        node = _node(depth, line.group("body"), frames[-1][1] if frames else 0.0)
        if node is None:
            continue
        nodes.append(node)
        if node.role == "iframe" and node.top is not None:
            frames.append((depth, node.top))
    return nodes


def _shown(node: Node) -> bool:
    """Whether a node gets a line of its own in the outline."""
    if node.role.startswith("/") or (node.role == "option" and node.ref is None):
        return False
    if node.role in _TRANSPARENT and not node.name and not node.inline:
        return node.ref is not None and "cursor=pointer" in node.attrs
    text = node.inline if node.role == "text" else node.name or node.inline
    return node.role != "text" or bool(text and not set(text.strip()) <= _SEPARATORS)


def _repeats_label(nodes: list[Node], index: int) -> bool:
    """A text line that only repeats the name of the control beside it, like a label's text next to its box."""
    node = nodes[index]
    if node.role != "text" or not node.inline:
        return False
    text = node.inline.strip().rstrip(":*").strip()
    neighbours = nodes[max(0, index - 1) : index] + nodes[index + 1 : index + 2]
    return any(n.ref is not None and n.name == text for n in neighbours)


def _options(nodes: list[Node], index: int) -> str:
    """A dropdown's options written on its line: ``options: "Red", "Blue"*``."""
    found: list[str] = []
    for child in nodes[index + 1 :]:
        if child.depth <= nodes[index].depth:
            break
        if child.role == "option" and child.ref is None:
            found.append(json.dumps(child.name, ensure_ascii=False) + ("*" if "selected" in child.attrs else ""))
    return f" options: {', '.join(found)}" if found else ""


def _label(node: Node) -> str:
    """The text of a node's line, without indent."""
    if node.role in _BARE_TEXT and not node.name:
        return node.inline or ""
    level = next((a.removeprefix("level=") for a in node.attrs if a.startswith("level=")), None)
    role = f"h{level}" if node.role == "heading" and level else node.role
    parts = [role]
    if node.name:
        parts.append(json.dumps(node.name, ensure_ascii=False))
    parts.extend(f"[{a}]" for a in node.attrs if a in _KEPT_ATTRS)
    if node.ref is not None and (node.role in _ACTIONABLE or "cursor=pointer" in node.attrs):
        parts.append(f"[{node.ref}]")
    text = " ".join(parts)
    return f"{text}: {node.inline}" if node.inline and node.inline != node.name else text


@dataclass(frozen=True, slots=True)
class Line:
    """One rendered outline line and the viewport top of the element it stands for."""

    text: str
    top: float | None


def outline_lines(nodes: list[Node]) -> list[Line]:
    """The outline's lines: hidden wrappers lift their children, so indent counts only shown ancestors."""
    lines: list[Line] = []
    shown_depths: list[int] = []  # snapshot depths of the shown ancestors of the current node
    last_top: float | None = None
    for index, node in enumerate(nodes):
        while shown_depths and shown_depths[-1] >= node.depth:
            shown_depths.pop()
        last_top = node.top if node.top is not None else last_top
        if not _shown(node) or _repeats_label(nodes, index):
            continue
        label = _label(node) + (_options(nodes, index) if node.role == "combobox" else "")
        if len(label) > _MAX_LINE_CHARS:
            label = label[: _MAX_LINE_CHARS - 1] + "…"
        lines.append(Line(text="  " * len(shown_depths) + label, top=last_top))
        shown_depths.append(node.depth)
    return lines


def _total(lines: list[Line]) -> int:
    return sum(len(line.text) + 1 for line in lines)


def fit_outline(lines: list[Line], budget: int, viewport_height: float) -> Outline:
    """The outline within ``budget`` characters: first lines far from the viewport go, then the end."""
    kept = lines
    if _total(kept) > budget:
        kept = [ln for ln in lines if ln.top is None or -viewport_height <= ln.top <= 3 * viewport_height]
    while kept and _total(kept) > budget:
        kept = kept[: max(1, len(kept) * budget // _total(kept) - 1)]
    cut = len(lines) - len(kept)
    note = (
        f"\n… {cut} lines outside the view or over the budget cut: scroll, or read_text for the whole text"
        if cut
        else ""
    )
    return Outline(text="\n".join(ln.text for ln in kept) + note, cut_lines=cut)
