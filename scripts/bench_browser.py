"""Browser-use benchmark on the local fixtures with Playwright's headless Chromium.

Prints, as medians over a few rounds: open time and outline size for each fixture, open→first act, and the latency of
a four-step form batch. The outline is the main token cost of every browser step, so its size is a budget like time.

Usage: uv run python scripts/bench_browser.py
"""

import asyncio
import statistics
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

from lekas.browser.act import StepLimits
from lekas.browser.chrome import launch_headless
from lekas.browser.session import BrowserSession, Limits
from lekas.core.act import Step
from lekas.core.browser import page_view_text

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "browser"
PAGES = ("form.html", "dialog.html", "upload.html", "slow.html", "heavy.html")
ROUNDS = 5
LIMITS = Limits(
    outline_chars=6000,
    snapshot_ms=8000,
    partial_depth=4,
    load_ms=1500,
    steps=StepLimits(action_ms=3000, settle_ms=300),
    read_chars=4000,
)


def ref_of(outline: str, label: str) -> str:
    """The ref at the end of the first outline line holding ``label``."""
    line = next(ln for ln in outline.splitlines() if label in ln)
    return line.rsplit("[", 1)[1].split("]")[0]


async def form_batch(session: BrowserSession) -> tuple[float, float]:
    """Milliseconds from open to the end of the first act, and of the four-step batch alone."""
    began = time.perf_counter()
    view = await session.open((FIXTURES / "form.html").as_uri(), None)
    await session.act([Step(do="fill", ref=ref_of(view.outline, 'textbox "Name"'), text="Ada")], None)
    first_act = time.perf_counter() - began
    view = await session.open((FIXTURES / "form.html").as_uri(), view.tab)  # a reload gives new refs
    began = time.perf_counter()
    steps = [
        Step(do="fill", ref=ref_of(view.outline, 'textbox "Name"'), text="Ada"),
        Step(do="select", ref=ref_of(view.outline, "combobox"), text="Red"),
        Step(do="check", ref=ref_of(view.outline, "checkbox")),
        Step(do="click", ref=ref_of(view.outline, 'button "Send"')),
    ]
    report = await session.act(steps, view.tab)
    if "failed" in report or "Thanks, you are signed up." not in report:
        message = f"the form batch did not go through:\n{report}"
        raise RuntimeError(message)
    return first_act * 1000, (time.perf_counter() - began) * 1000


async def bench() -> None:
    """Run the rounds and print one line per measure."""
    opens: dict[str, list[float]] = {name: [] for name in PAGES}
    chars: dict[str, int] = {}
    first_acts: list[float] = []
    batches: list[float] = []
    async with async_playwright() as playwright:
        context = await launch_headless(playwright, Path(tempfile.mkdtemp(prefix="lekas-bench-")))
        for _ in range(ROUNDS):
            session = BrowserSession(context, LIMITS)
            for name in PAGES:
                began = time.perf_counter()
                view = await session.open((FIXTURES / name).as_uri(), None)
                opens[name].append((time.perf_counter() - began) * 1000)
                chars[name] = len(page_view_text(view))
            first_act, batch = await form_batch(session)
            first_acts.append(first_act)
            batches.append(batch)
            await session.close()
        await context.close()
    for name in PAGES:
        sys.stdout.write(f"open {name}: {statistics.median(opens[name]):.0f} ms, {chars[name]} chars\n")
    sys.stdout.write(f"open -> first act (form): {statistics.median(first_acts):.0f} ms\n")
    sys.stdout.write(f"act batch, 4 steps (form): {statistics.median(batches):.0f} ms\n")


if __name__ == "__main__":
    asyncio.run(bench())
