"""The lines that say what a page shows instead of the expected text. Pure."""

from lekas.core.blockers import NOTHING, InvalidField, PageBlockers, blockers_lines


def test_a_page_with_nothing_wrong_says_so() -> None:
    assert blockers_lines(PageBlockers(invalid=[], alerts=[], dialogs=[])) == [NOTHING]


def test_each_blocker_gets_a_line_and_a_field_without_a_message_says_so() -> None:
    found = PageBlockers(
        invalid=[InvalidField(field="E-mail", message="Include an @"), InvalidField(field="Name", message="")],
        alerts=["Fix the errors"],
        dialogs=["Cookies"],
    )
    assert blockers_lines(found) == [
        "The page shows instead:",
        '- invalid field "E-mail": Include an @',
        '- invalid field "Name": marked invalid, no message',
        "- alert: Fix the errors",
        '- dialog "Cookies"',
    ]


def test_long_lists_and_long_texts_are_cut() -> None:
    found = PageBlockers(
        invalid=[InvalidField(field=f"f{n}", message="m" * 500) for n in range(9)],
        alerts=["a"] * 7,
        dialogs=["d"] * 4,
    )
    lines = blockers_lines(found)
    assert len(lines) == 1 + 5 + 3 + 2
    assert all(len(line) < 260 for line in lines)
