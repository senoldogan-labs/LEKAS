"""The accessibility outline: silent containers skipped, refs on controls, a line budget."""

import pytest

from lekas.core.ax_outline import AXNode, outline_of, ref_of


def node(role: str, label: str, children: tuple[AXNode, ...]) -> AXNode:
    return AXNode(role=role, label=label, value="", children=children)


WINDOW = node(
    "AXWindow",
    "Calc",
    (
        node("AXGroup", "", (AXNode(role="AXStaticText", label="", value="42", children=()),)),
        node("AXGroup", "", (node("AXButton", "7", ()), node("AXButton", "8", ()))),
        node("AXButton", "x" * 100, ()),
    ),
)


def test_outline_skips_silent_containers_and_gives_refs_to_controls() -> None:
    outline = outline_of(WINDOW, 10)
    assert outline.text.splitlines() == [
        'window "Calc"',
        '  statictext = "42"',
        '  [e1] button "7"',
        '  [e2] button "8"',
        f'  [e3] button "{"x" * 79}…"',
    ]
    assert outline.refs == {"e1": (1, 0), "e2": (1, 1), "e3": (2,)}
    assert outline.left_out == 0


def test_outline_counts_what_it_leaves_out() -> None:
    outline = outline_of(WINDOW, 2)
    assert len(outline.text.splitlines()) == 2
    assert outline.left_out == 3
    assert list(outline.refs) == []


def test_ref_of_finds_a_control_by_role_and_label() -> None:
    outline = outline_of(WINDOW, 10)
    assert ref_of(outline, "button", "8") == "e2"
    with pytest.raises(LookupError):
        ref_of(outline, "button", "9")
