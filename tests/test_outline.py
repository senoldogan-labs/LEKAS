"""The compact outline built from Playwright's AI aria snapshot (pure functions, recorded snapshot text)."""

from lekas.core.outline import fit_outline, outline_lines, parse_snapshot

# Recorded from headless Chromium 159 on tests/fixtures/browser/form.html with mode="ai" and boxes=True, then cut.
SNAPSHOT = """- generic [active] [ref=e1] [box=8,8,1264,704]:
  - navigation [ref=e2] [box=8,8,1264,18]:
    - link "Home" [ref=e3] [cursor=pointer] [box=8,8,39,18]:
      - /url: "#home"
    - text: "|"
    - link "About" [ref=e4] [cursor=pointer] [box=58,8,40,18]:
      - /url: "#about"
  - main [ref=e5] [box=8,47,1264,357]:
    - heading "Sign up" [level=1] [ref=e6] [box=8,47,1264,37]
    - generic [ref=e9] [box=8,107,195,18]:
      - text: Name
      - textbox "Name" [ref=e10] [box=50,106,153,21]
    - combobox "Colour" [ref=e11] [box=8,129,45,19]:
      - option "Red" [box=0,0,0,0]
      - option "Blue" [selected] [box=0,0,0,0]
    - checkbox "I accept the terms" [checked] [ref=e12] [box=61,130,13,13]
    - button "Say \\"hi\\"" [ref=e13] [cursor=pointer] [box=117,128,47,21]
    - paragraph [ref=e14] [box=8,165,1264,18]: Thanks, you are signed up.
    - iframe [ref=e18] [box=8,251,304,154]:
      - button "Inside the frame" [ref=f1e2] [box=8,8,46,21]
"""

EXPECTED = """navigation
  link "Home" [e3]
  link "About" [e4]
main
  h1 "Sign up"
  textbox "Name" [e10]
  combobox "Colour" [e11] options: "Red", "Blue"*
  checkbox "I accept the terms" [checked] [e12]
  button "Say \\"hi\\"" [e13]
  Thanks, you are signed up.
  iframe
    button "Inside the frame" [f1e2]"""


def test_the_outline_keeps_what_a_model_acts_on_and_drops_scaffolding() -> None:
    outline = fit_outline(outline_lines(parse_snapshot(SNAPSHOT)), 10_000, 720)
    assert outline.text == EXPECTED
    assert outline.cut_lines == 0


def test_boxes_inside_an_iframe_are_moved_by_the_iframe_top() -> None:
    frame_button = parse_snapshot(SNAPSHOT)[-1]
    assert frame_button.top == 251 + 8


def feed(posts: int) -> str:
    """A long feed's snapshot: one article per 100 pixels, each with a link and a button."""
    lines = ["- main [ref=e1] [box=0,0,1280,99999]:"]
    for n in range(posts):
        lines.append(f"  - article [ref=a{n}] [box=0,{n * 100},1280,90]:")
        lines.append(f'    - link "Post {n}" [ref=l{n}] [box=0,{n * 100},80,18]:')
        lines.append(f"      - /url: /p/{n}")
        lines.append(f'    - button "Like {n}" [ref=b{n}] [box=0,{n * 100 + 40},50,20]')
    return "\n".join(lines)


def test_a_long_page_keeps_the_view_first_and_says_what_it_cut() -> None:
    lines = outline_lines(parse_snapshot(feed(2000)))
    outline = fit_outline(lines, 3000, 700)
    assert len(outline.text) <= 3000 + 120
    assert 'link "Post 0" [l0]' in outline.text
    assert "Post 1999" not in outline.text
    assert outline.text.endswith("scroll, or read_text for the whole text")
    assert outline.cut_lines == len(lines) - outline.text.count("\n")
