"""browser_wait_for against a slow page in headless Chromium: conditions the model need not guess."""

from pathlib import Path

import pytest

from lekas.browser.session import BrowserSession
from lekas.core.act import Step
from lekas.core.reading import WaitError, WaitInput

pytestmark = pytest.mark.anyio


async def send_order(session: BrowserSession, pages: Path) -> str:
    """Open the slow checkout, click Place order, and return the form's ref."""
    view = await session.open((pages / "slow.html").as_uri(), None)
    button = next(ln for ln in view.outline.splitlines() if "Place order" in ln)
    await session.act([Step(do="click", ref=button.rsplit("[", 1)[1].rstrip("]"))], None)
    return button.rsplit("[", 1)[1].rstrip("]")


async def test_waiting_for_the_sent_form_to_go_reports_what_changed(session: BrowserSession, pages: Path) -> None:
    button = await send_order(session, pages)
    report = await session.wait_for(WaitInput(until="gone", ref=button))
    assert report.startswith("wait gone: met in ")
    assert "Place order" not in report
    assert "Confirming" in report
    again = await session.wait_for(WaitInput(until="gone", ref=button, timeout_ms=300))
    assert again.startswith("wait gone: met in ")


async def test_waiting_for_the_url_and_for_quiet(session: BrowserSession, pages: Path) -> None:
    await send_order(session, pages)
    moved = await session.wait_for(WaitInput(until="url_change", text="#done"))
    assert moved.startswith("wait url_change: met in ")
    assert "slow.html#done" in moved.splitlines()[1]
    already = await session.wait_for(WaitInput(until="url_change", text="#done", timeout_ms=300))
    assert already.startswith("wait url_change: met in ")
    quiet = await session.wait_for(WaitInput(until="quiet"))
    assert quiet.startswith("wait quiet: met in ")


async def test_a_wait_that_is_not_met_says_so_without_failing(session: BrowserSession, pages: Path) -> None:
    await session.open((pages / "slow.html").as_uri(), None)
    report = await session.wait_for(WaitInput(until="appears", text="Thank you!", timeout_ms=300))
    assert report.splitlines()[0] == "wait appears: not met in 300 ms"
    assert report.endswith("The outline did not change.")
    with pytest.raises(WaitError, match="needs the ref"):
        await session.wait_for(WaitInput(until="gone"))
