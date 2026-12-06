"""Pure parts of computer use: app names and screenshot geometry."""

from lekas.core.desktop import Picture, Rect, is_bundle_id, names_match, picture_text


def test_names_match_shown_name_bundle_name_or_id() -> None:
    names = ("Hesap Makinesi", "Calculator.app", "com.apple.calculator")
    assert names_match("calculator", names)
    assert names_match("Hesap makinesi", names)
    assert names_match("com.apple.Calculator", names)
    assert not names_match("Calc", names)


def test_picture_text_maps_pixels_to_points() -> None:
    picture = Picture(area=Rect(x=1044, y=275, width=230, height=408), width=460, height=816)
    assert picture_text("w", picture) == (
        "w at (1044,275) 230x408 pt; image 460x816 px; screen point = (1044 + px*0.5, 275 + py*0.5)"
    )


def test_is_bundle_id_tells_ids_from_names() -> None:
    assert is_bundle_id("com.apple.calculator")
    assert not is_bundle_id("Calculator")
    assert not is_bundle_id("Hesap Makinesi")
