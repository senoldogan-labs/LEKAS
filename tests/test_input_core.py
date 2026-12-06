"""The owner's input events: what the apps may send, and how a position in the picture becomes one in the page."""

import pytest
from pydantic import TypeAdapter, ValidationError

from lekas.core.input import InputBatch, InputEvent, css_position, key_chord

EVENT = TypeAdapter[InputEvent](InputEvent)


def test_a_position_in_the_picture_becomes_css_pixels_of_the_viewport() -> None:
    assert css_position(0.5, 0.25, 390, 844) == (195.0, 211.0)
    assert css_position(0.0, 1.0, 1280, 720) == (0.0, 720.0)


@pytest.mark.parametrize(
    ("key", "chord"),
    [
        ("Enter", ((), "Enter")),
        ("Shift+Tab", (("Shift",), "Tab")),
        ("Control+Shift+a", (("Control", "Shift"), "a")),
        ("+", ((), "+")),
        ("Control++", (("Control",), "+")),
    ],
)
def test_a_key_press_splits_into_its_modifiers_and_its_key(key: str, chord: tuple[tuple[str, ...], str]) -> None:
    assert key_chord(key) == chord


@pytest.mark.parametrize(
    "event",
    [
        {"kind": "move", "x": 0.5, "y": 0.5},
        {"kind": "down", "x": 0, "y": 1, "button": "right", "clicks": 3},
        {"kind": "wheel", "x": 0.1, "y": 0.9, "dx": -4000, "dy": 4000},
        {"kind": "key", "key": "Control+Alt+Shift+Meta+a"},
        {"kind": "text", "text": "x" * 500},
    ],
)
def test_events_inside_the_limits_are_accepted(event: dict[str, object]) -> None:
    assert EVENT.validate_python(event).kind == event["kind"]


@pytest.mark.parametrize(
    "event",
    [
        {"kind": "move", "x": 1.01, "y": 0.5},
        {"kind": "down", "x": 0.5, "y": 0.5, "button": "middle", "clicks": 1},
        {"kind": "up", "x": 0.5, "y": 0.5, "button": "left", "clicks": 4},
        {"kind": "wheel", "x": 0.5, "y": 0.5, "dx": 0, "dy": 4000.5},
        {"kind": "key", "key": "Control+Alt+Shift+Meta+Control+a"},
        {"kind": "key", "key": "Hyper+a"},
        {"kind": "key", "key": "Shift+"},
        {"kind": "text", "text": ""},
        {"kind": "text", "text": "x" * 501},
        {"kind": "scroll"},
    ],
)
def test_events_outside_the_limits_are_refused(event: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_python(event)


def test_a_batch_holds_one_to_sixty_four_events() -> None:
    move = {"kind": "move", "x": 0.5, "y": 0.5}
    assert len(InputBatch.model_validate({"events": [move] * 64}).events) == 64
    for events in ([], [move] * 65):
        with pytest.raises(ValidationError):
            InputBatch.model_validate({"events": events})
