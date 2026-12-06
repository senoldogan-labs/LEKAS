"""The accessibility tree as a compact outline: one line per element that says something or can be acted on, short
refs (`e1`, `e2`, ...) only on elements an action can target. Pure: tree in, text and ref paths out."""

from pydantic import BaseModel, ConfigDict

# Roles whose elements get a ref: the ones a press, a value or a key press can target.
ACTIONABLE_ROLES = frozenset(
    {
        "AXButton",
        "AXCheckBox",
        "AXRadioButton",
        "AXPopUpButton",
        "AXMenuButton",
        "AXMenuItem",
        "AXMenuBarItem",
        "AXComboBox",
        "AXTextField",
        "AXTextArea",
        "AXSearchField",
        "AXSecureTextField",
        "AXSlider",
        "AXIncrementor",
        "AXLink",
        "AXTab",
        "AXDisclosureTriangle",
        "AXCell",
        "AXRow",
    }
)
TEXT_LIMIT = 80


class AXNode(BaseModel):
    """One accessibility element as read: its role, its label (title or description) and value, its children."""

    model_config = ConfigDict(frozen=True)

    role: str
    label: str
    value: str
    children: tuple["AXNode", ...]


class Outline(BaseModel):
    """The outline text, each ref's path of child indexes from the root, and how many elements were left out."""

    model_config = ConfigDict(frozen=True)

    text: str
    refs: dict[str, tuple[int, ...]]
    left_out: int


def short_text(text: str) -> str:
    """``text`` on one line, cut to TEXT_LIMIT characters."""
    flat = " ".join(text.split())
    return flat if len(flat) <= TEXT_LIMIT else flat[: TEXT_LIMIT - 1] + "…"


def role_name(role: str) -> str:
    """``AXButton`` as ``button``."""
    return role.removeprefix("AX").lower() or "element"


def node_line(node: AXNode, ref: str) -> str:
    """One outline line without its indent: ``[e3] button "OK" = "value"``."""
    parts = [f"[{ref}]"] if ref else []
    parts.append(role_name(node.role))
    if node.label:
        parts.append(f'"{short_text(node.label)}"')
    if node.value:
        parts.append(f'= "{short_text(node.value)}"')
    return " ".join(parts)


def outline_of(root: AXNode, max_lines: int) -> Outline:
    """The compact outline of ``root``: silent containers are skipped (their children move up a level), and at most
    ``max_lines`` lines are written; the rest are counted in ``left_out``."""
    lines: list[str] = []
    refs: dict[str, tuple[int, ...]] = {}
    seen = 0
    stack: list[tuple[AXNode, tuple[int, ...], int]] = [(root, (), 0)]
    while stack:
        node, path, depth = stack.pop()
        actionable = node.role in ACTIONABLE_ROLES
        shown = actionable or bool(node.label or node.value)
        if shown:
            seen += 1
        if shown and len(lines) < max_lines:
            ref = f"e{len(refs) + 1}" if actionable else ""
            if ref:
                refs[ref] = path
            lines.append("  " * depth + node_line(node, ref))
        child_depth = depth + 1 if shown else depth
        stack.extend((child, (*path, index), child_depth) for index, child in reversed(list(enumerate(node.children))))
    return Outline(text="\n".join(lines), refs=refs, left_out=seen - len(lines))


def ref_of(outline: Outline, role: str, label: str) -> str:
    """The ref of the first element with ``role`` (``button``) and ``label`` in ``outline``; raises LookupError."""
    wanted = f'] {role} "{label}"'
    for line in outline.text.splitlines():
        if line.strip().startswith("[e") and wanted in line:
            return line.strip()[1:].split("]")[0]
    raise LookupError(f"no {role} labelled {label!r} in the outline")
