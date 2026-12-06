"""Pure parts of desktop_act: key chords and the change report."""

import pytest

from lekas.core.desktop_act import outline_change, parse_chord


def test_parse_chord_reads_modifiers_aliases_and_keys() -> None:
    assert parse_chord("cmd+shift+s").model_dump() == {"key_code": 1, "flags": (1 << 20) | (1 << 17), "character": "s"}
    assert parse_chord("Return").model_dump() == {"key_code": 36, "flags": 0, "character": None}
    assert parse_chord("option+F12").model_dump() == {"key_code": 111, "flags": 1 << 19, "character": None}


def test_a_punctuation_chord_carries_its_character_for_any_layout() -> None:
    assert parse_chord("cmd+/").character == "/"


@pytest.mark.parametrize("chord", ["cmd+", "hyper+s", "cmd+enterr"])
def test_parse_chord_names_the_unknown_part(chord: str) -> None:
    with pytest.raises(ValueError, match="unknown key"):
        parse_chord(chord)


def test_outline_change_ignores_renumbered_refs_and_shows_new_ones() -> None:
    before = 'window "C"\n  statictext = "7"\n  [e1] button "AC"\n  [e2] button "7"'
    after = 'window "C"\n  statictext = "9"\n  [e1] button "C"\n  [e3] button "7"'
    assert outline_change(before, after).splitlines() == [
        '- button "AC"',
        '- statictext = "7"',
        '+ statictext = "9"',
        '+ [e1] button "C"',
    ]
    assert outline_change(before, before) == "no visible change"
