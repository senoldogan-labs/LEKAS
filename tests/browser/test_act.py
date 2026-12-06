"""browser_act against real pages in headless Chromium: batches, change reports, blocked clicks and uploads."""

import asyncio
import re
import time
from pathlib import Path

import anyio
import pytest
from playwright.async_api import Route

from lekas.browser.session import BrowserSession
from lekas.core.act import Step, StepError

pytestmark = pytest.mark.anyio


def ref_of(outline: str, label: str) -> str:
    """The ref on the outline line that holds ``label``."""
    line = next(ln for ln in outline.splitlines() if label in ln)
    found = re.search(r"\[([ef]\d+(?:e\d+)?)\]$|\[([ef]\d+(?:e\d+)?)\] ", line)
    assert found is not None, line
    return found.group(1) or found.group(2)


async def test_a_whole_form_runs_in_one_batch_and_reports_what_changed(session: BrowserSession, pages: Path) -> None:
    view = await session.open((pages / "form.html").as_uri(), None)
    out = view.outline
    report = await session.act(
        [
            Step(do="fill", ref=ref_of(out, 'textbox "Name"'), text="Ada"),
            Step(do="select", ref=ref_of(out, 'combobox "Colour"'), text="Red"),
            Step(do="check", ref=ref_of(out, "I accept the terms")),
            Step(do="click", ref=ref_of(out, 'button "Send"')),
        ],
        None,
    )
    assert report.splitlines()[:4] == [
        f"1. fill {ref_of(out, 'textbox')}: ok",
        f"2. select {ref_of(out, 'combobox')}: ok",
        f"3. check {ref_of(out, 'checkbox')}: ok",
        f"4. click {ref_of(out, 'button "Send"')}: ok",
    ]
    assert "+   Thanks, you are signed up." in report
    assert f'- button "Send" [{ref_of(out, 'button "Send"')}]' in report


async def test_a_click_that_changes_nothing_says_so(session: BrowserSession, pages: Path) -> None:
    view = await session.open((pages / "form.html").as_uri(), None)
    report = await session.act([Step(do="click", ref=ref_of(view.outline, "Does nothing"))], None)
    assert report.splitlines()[0].endswith(": nothing changed")
    assert report.endswith("The outline did not change.")


async def test_a_click_behind_a_dialog_fails_fast_naming_the_dialog_and_stops_the_batch(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "dialog.html").as_uri(), None)
    add = ref_of(view.outline, "Add to cart")
    began = time.perf_counter()
    report = await session.act([Step(do="click", ref=add), Step(do="click", ref=add)], None)
    assert time.perf_counter() - began < 1.0  # the action timeout is 2 s; a covered click does not wait for it
    first, header = report.splitlines()[:2]
    assert first == f'1. click {add}: failed: covered by dialog "Cookies"; act on it first'
    assert header.startswith("[t1] Shop")  # the second step did not run
    assert await session.page(None)[1].locator("[data-lekas-cover]").count() == 0  # the mark on the cover is gone
    accept = ref_of(view.outline, "Accept all")
    report = await session.act([Step(do="click", ref=accept), Step(do="click", ref=add)], None)
    assert report.endswith("Cart: 1 item")
    assert "Accept all" not in report


async def test_a_check_behind_a_full_page_curtain_fails_fast_and_stops_the_batch(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "curtain.html").as_uri(), None)
    box = ref_of(view.outline, "Subscribe")
    began = time.perf_counter()
    report = await session.act([Step(do="check", ref=box), Step(do="uncheck", ref=box)], None)
    assert time.perf_counter() - began < 1.0
    first, header = report.splitlines()[:2]
    assert first == f"1. check {box}: failed: covered by Please wait; act on it first", first
    assert header.startswith("[t1] Newsletter")


async def test_a_click_waits_out_a_spinner_over_its_card_instead_of_failing(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "spinner.html").as_uri(), None)
    began = time.perf_counter()
    report = await session.act([Step(do="click", ref=ref_of(view.outline, "Pay"))], None)
    assert time.perf_counter() - began > 0.7  # it waited for the spinner, which lasts 1 s
    assert report.splitlines()[0].endswith(": ok"), report
    assert "Paid" in report  # the page's own text "Not paid" has a lower-case p


async def test_a_dead_click_on_a_page_that_changes_by_itself_says_nothing_changed_and_a_live_one_ok(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "live.html").as_uri(), None)
    await anyio.sleep(0.8)  # the model reads the outline for longer than this before it acts
    dead, live = ref_of(view.outline, "Does nothing"), ref_of(view.outline, "Add one")
    for _ in range(3):
        report = await session.act([Step(do="click", ref=dead)], None)
        assert report.splitlines()[0] == f"1. click {dead}: nothing changed", report
        report = await session.act([Step(do="click", ref=live)], None)
        assert report.splitlines()[0] == f"1. click {live}: ok", report


async def test_a_dialog_is_dismissed_by_default_and_the_step_says_what_the_page_asked(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "dialogs.html").as_uri(), None)
    delete, save = ref_of(view.outline, "Delete files"), ref_of(view.outline, "Save")
    report = await session.act([Step(do="click", ref=delete)], None)
    assert (
        report.splitlines()[0]
        == f"1. click {delete}: nothing changed; the page asked: confirm 'Delete 3 files?'; dismissed"
    )
    assert report.endswith("The outline did not change.")  # dismissed: nothing was deleted
    report = await session.act([Step(do="click", ref=save)], None)
    assert report.splitlines()[0] == f"1. click {save}: ok; the page asked: alert 'Saved!'; dismissed"
    assert "+ Saved" in report


async def test_accept_dialog_says_yes_to_the_next_dialog_only_and_answers_a_prompt(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "dialogs.html").as_uri(), None)
    delete, rename = ref_of(view.outline, "Delete files"), ref_of(view.outline, "Rename")
    report = await session.act([Step(do="accept_dialog"), Step(do="click", ref=delete)], None)
    first, second = report.splitlines()[:2]
    assert first == "1. accept_dialog: ok, the next dialog will be accepted"
    assert second == f"2. click {delete}: ok; the page asked: confirm 'Delete 3 files?'; accepted"
    assert "+ Deleted 3 files" in report
    report = await session.act([Step(do="click", ref=delete)], None)  # nothing is accepted unless a step asks
    assert "dismissed" in report.splitlines()[0]
    report = await session.act([Step(do="accept_dialog", text="Ada"), Step(do="click", ref=rename)], None)
    assert report.splitlines()[1] == f"2. click {rename}: ok; the page asked: prompt 'New name?'; accepted with 'Ada'"
    assert "+ Renamed to Ada" in report
    report = await session.act([Step(do="accept_dialog")], None)
    assert report.splitlines()[1] == "accept_dialog was not used: no dialog opened after it"
    report = await session.act([Step(do="click", ref=delete)], None)  # and the unused order did not wait for later
    assert "dismissed" in report.splitlines()[0]


async def test_a_click_under_a_sticky_header_still_scrolls_out_from_under_it(
    session: BrowserSession, pages: Path
) -> None:
    view = await session.open((pages / "sticky.html").as_uri(), None)
    report = await session.act([Step(do="click", ref=ref_of(view.outline, "Buy now"))], None)
    assert report.splitlines()[0].endswith(": ok")
    assert "Bought" in report


async def test_uploads_work_on_a_file_input_and_on_a_button_that_opens_the_chooser(
    session: BrowserSession, pages: Path, tmp_path: Path
) -> None:
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    view = await session.open((pages / "upload.html").as_uri(), None)
    report = await session.act(
        [
            Step(do="upload", ref=ref_of(view.outline, "CV"), files=[str(cv)]),
            Step(do="upload", ref=ref_of(view.outline, "Choose a photo"), files=[str(cv)]),
        ],
        None,
    )
    assert "cv: cv.pdf" in report
    assert "photo: cv.pdf" in report


async def test_a_bad_batch_is_refused_before_any_step_runs(session: BrowserSession, pages: Path) -> None:
    await session.open((pages / "form.html").as_uri(), None)
    with pytest.raises(StepError, match="step 2"):
        await session.act([Step(do="press", text="Tab"), Step(do="fill", text="x")], None)
    report = await session.act([Step(do="click", ref="e999")], None)
    assert report.startswith("1. click e999: failed: no element [e999]")


async def test_a_click_whose_navigation_answers_slowly_is_sent_once(session: BrowserSession, pages: Path) -> None:
    orders: list[str] = []

    async def slow_shop(route: Route) -> None:
        orders.append(route.request.method)
        await asyncio.sleep(0.7)  # longer than the short first try of a click
        await route.fulfill(content_type="text/html", body="<title>Ordered</title><p>Thanks for your order</p>")

    view = await session.open((pages / "order.html").as_uri(), None)
    await session.page(None)[1].context.route("https://shop.lekas.test/**", slow_shop)
    report = await session.act([Step(do="click", ref=ref_of(view.outline, "Place order"))], None)
    assert orders == ["POST"], report  # a second try after the click was done would order twice
    assert "failed" not in report.splitlines()[0], report
